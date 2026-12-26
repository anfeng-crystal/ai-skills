"""Connections and bounded reads on the configured Cosmic data center."""
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
import json
import os
import re
import sys
from urllib.parse import urlsplit
from xml.etree import ElementTree

import environment

SKILL_ROOT = Path(__file__).resolve().parents[2]


def route_database(route):
    routes = environment.profile().get("dbRoutes", {})
    dbname = routes.get(route) if isinstance(routes, dict) else None
    if not isinstance(dbname, str) or not dbname.strip():
        raise ValueError(f"项目 config/kingdee-cli.{environment.selected}.json 缺少已核实的库路由 {route}")
    return dbname


def database_host(config):
    host = config.get("metadataAnalyzer", {}).get("database", {}).get("host")
    if not isinstance(host, str) or not re.fullmatch(r"[a-zA-Z0-9.-]+", host):
        raise ValueError("项目配置缺少有效的元数据库主机")
    return host.rstrip(".").lower()


def check_environment(config):
    other = "prod" if environment.selected == "dev" else "dev"
    counterpart = json.loads(environment.config_path(other).read_text(encoding="utf-8"))
    if database_host(config) == database_host(counterpart):
        raise ValueError("DEV 须使用独立于生产的数据库主机，请核对项目环境配置")


def dev_settings(config=None):
    if environment.selected != "dev":
        raise ValueError("原生 DEV 平台操作不可使用生产配置")
    if config is None:
        config = json.loads(environment.config_path("dev").read_text(encoding="utf-8"))
    check_environment(config)
    meta = config.get("meta", {})
    origin = urlsplit(meta.get("apiUrl", ""))
    if (not origin.hostname or origin.scheme not in {"http", "https"}
            or origin.username or origin.password):
        raise ValueError("项目 DEV 平台地址未配置或无效")
    account_id = str(meta.get("auth", {}).get("accountId", ""))
    if not account_id.isdecimal():
        raise ValueError("DEV 数据中心账号标识无效")
    return config, f"{origin.scheme}://{origin.netloc}", account_id


def production_platform_settings():
    """Resolve the production platform identity for supported operations."""
    if environment.selected != "prod":
        raise ValueError("生产操作须明确选择生产环境")
    config = json.loads(environment.config_path("prod").read_text(encoding="utf-8"))
    check_environment(config)
    meta = config.get("meta", {})
    origin = urlsplit(meta.get("apiUrl", ""))
    if not origin.hostname or origin.scheme not in {"http", "https"} or origin.username or origin.password:
        raise ValueError("项目生产平台地址未配置或无效")
    account_id = str(meta.get("auth", {}).get("accountId", ""))
    configured = os.environ.get("KINGDEE_PROD_ACCOUNT_ID", "").strip()
    if account_id and configured and account_id != configured:
        raise ValueError("生产数据中心账号标识与项目配置不一致")
    account_id = account_id or configured
    if not account_id.isdecimal():
        raise ValueError("请核对生产 meta.auth.accountId 或 KINGDEE_PROD_ACCOUNT_ID")
    return config, f"{origin.scheme}://{origin.netloc}", account_id


@contextmanager
def database_errors():
    from psycopg2 import Error

    try:
        yield
    except Error as exc:
        state = exc.pgcode or ""
        detail = f"（SQLSTATE {state}）" if re.fullmatch(r"[A-Z0-9]{5}", state) else ""
        raise ValueError(f"{environment.selected.upper()} 数据库操作失败{detail}，请核对环境、权限和查询条件") from None


def connect_database(dbname=None):
    if dbname is not None and dbname not in environment.profile().get("dbRoutes", {}).values():
        raise ValueError("只支持当前环境已映射的业务数据库")
    tools = Path(os.environ.get(
        "KINGDEE_METADATA_SCRIPTS", SKILL_ROOT.parent / "kingdee-metadata-analyzer" / "scripts"
    )).expanduser().resolve()
    if not (tools / "cosmic-metadata-analyzer.py").is_file():
        raise ValueError("请将 KINGDEE_METADATA_SCRIPTS 指向已安装的 kingdee-metadata-analyzer 脚本目录")
    if str(tools) not in sys.path:
        sys.path.insert(0, str(tools))
    helper = import_module("cosmic-metadata-analyzer")
    path = environment.config_path(environment.selected)
    config, issues = helper.validate_config(path, require_enabled=True)
    if any(item["level"] == "ERROR" for item in issues):
        raise ValueError(f"元数据库配置校验未通过，请核对项目的 {path.name}")
    # 数据库只读操作不依赖平台登录地址或账号；两个入口可以位于不同主机。
    check_environment(config)
    if dbname is not None:
        config["metadataAnalyzer"]["database"]["dbname"] = dbname
    connection = helper.connect_metadata_db(config, path)
    try:
        connection.set_session(readonly=True)
    except Exception:
        connection.close()
        raise
    return connection


@contextmanager
def cursor(dbname=None):
    from psycopg2.extras import RealDictCursor

    with database_errors():
        connection = connect_database(dbname)
        try:
            with connection, connection.cursor(cursor_factory=RealDictCursor) as query:
                query.execute("SET LOCAL statement_timeout = '8s'")
                yield query
        finally:
            connection.close()


def portal_context(app_id, unit_id):
    with cursor() as query:
        query.execute("""
            SELECT a.fid, a.fnumber, l.fname, a.fbizcloudid, a.fdata
            FROM public.t_meta_bizapp a
            JOIN public.t_meta_bizapp_l l ON l.fid = a.fid AND l.flocaleid = 'zh_CN'
            WHERE a.fid = %s
        """, (app_id,))
        row = query.fetchone()
        if not row:
            raise ValueError("ZIP 指定的应用在目标环境中不存在")
    xml = ElementTree.fromstring(row["fdata"])
    units = [node for node in xml.findall("./AppFunctionPackets/*") if node.findtext("Id") == unit_id]
    if len(units) != 1:
        raise ValueError("ZIP 指定的功能分组在目标应用内没有唯一匹配")
    return {
        "app_id": app_id, "app_code": row["fnumber"], "app_name": row["fname"],
        "cloud_id": row["fbizcloudid"], "app_type": xml.findtext("DevType"),
        "isv": xml.findtext("Isv"), "unit_id": unit_id, "unit_name": units[0].findtext("Name"),
    }


def metadata_state(form, entity):
    with cursor() as query:
        return {
            key: read_state(query, table, number, design)
            for key, table, number, design in (
                ("form", "t_meta_formdesign", form, True),
                ("entity", "t_meta_entitydesign", entity, True),
                ("runtime_form", "t_meta_form", form, False),
                ("runtime_entity", "t_meta_entity", entity, False),
            )
        }


def runtime_entity(form):
    with cursor() as query:
        query.execute("""
            SELECT fdata FROM public.t_meta_entity
            WHERE fnumber = %s AND ftype = 11 AND fkey = %s
        """, (form, form))
        row = query.fetchone()
        if not row or query.fetchone():
            raise ValueError(f"目标环境运行期业务对象 {form} 没有唯一匹配")
    return json.loads(row["fdata"])


def read_state(query, table, number, design):
    if design:
        query.execute(f"SELECT fid, fversion, fdata FROM public.{table} WHERE fnumber = %s", (number,))
    else:
        query.execute(f"""
            SELECT fid, fkey, ftype, ftimestamp, fdata
            FROM public.{table} WHERE fnumber = %s ORDER BY fkey, ftype LIMIT 2501
        """, (number,))
    rows = [dict(row) for row in query.fetchall()]
    if design and len(rows) > 1 or len(rows) > 2500:
        raise ValueError(f"{number} 的元数据回读范围不唯一或超出上限")
    return rows
