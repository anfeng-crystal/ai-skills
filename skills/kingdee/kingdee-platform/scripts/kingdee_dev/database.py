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


class RoutedDatabase(str):
    """Keep the logical route when two clusters share a database name."""

    def __new__(cls, name, route):
        value = super().__new__(cls, name)
        value.route = route
        return value


def route_database(route):
    profile = environment.profile()
    routes = profile.get("dbRoutes", {})
    dbname = routes.get(route) if isinstance(routes, dict) else None
    if not isinstance(dbname, str) or not dbname.strip():
        raise ValueError(f"项目 config/kingdee-cli.{environment.selected}.json 缺少已核实的库路由 {route}")
    dedicated = profile.get("dbRoutesWithHosts")
    if dedicated is not None and (not isinstance(dedicated, list) or not all(
            isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_]+", key) for key in dedicated)):
        raise ValueError("dbRoutesWithHosts 须为独立连接的路由标识数组")
    if dedicated and route in dedicated:
        return RoutedDatabase(dbname, route)
    return dbname


def database_endpoint(database):
    host = database.get("host")
    port = str(database.get("port", 5432))
    if not isinstance(host, str) or not re.fullmatch(r"[a-zA-Z0-9.-]+", host) or not host.rstrip("."):
        raise ValueError("项目配置缺少有效的元数据库主机")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("项目配置缺少有效的元数据库端口")
    return host.rstrip(".").lower(), int(port)


def read_counterpart_config(label):
    path = environment.config_path(label)
    if not path.exists():
        return {}
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError(f"{path.name} 须为项目配置对象")
    return config


def check_environment(config):
    database = config.get("metadataAnalyzer", {}).get("database", {})
    endpoint = database_endpoint(database)
    other = "prod" if environment.selected == "dev" else "dev"
    counterpart = read_counterpart_config(other).get("metadataAnalyzer", {}).get("database", {})
    if counterpart.get("host") is None or endpoint != database_endpoint(counterpart):
        return
    target = database.get("dbname")
    other_dbname = counterpart.get("dbname")
    other_routes = environment.read_profile(other).get("dbRoutes", {})
    if not target or not other_dbname or target == other_dbname or target in other_routes.values():
        raise ValueError("两个环境的数据库目标重叠，请核对主机、端口、库名及业务路由")


def site_origin(value):
    if not isinstance(value, str):
        return None
    origin = urlsplit(value)
    if not origin.hostname or origin.scheme not in {"http", "https"} or origin.username or origin.password:
        return None
    port = origin.port
    if port == 0:
        return None
    if port == (443 if origin.scheme == "https" else 80):
        port = None
    host = origin.hostname
    if ":" in host:
        host = f"[{host}]"
    authority = f"{host.rstrip('.')}:{port}" if port else host.rstrip(".")
    return f"{origin.scheme}://{authority}"


def platform_settings(config=None):
    """Return the selected project configuration, site and data center."""
    label = environment.selected
    if config is None:
        path = environment.config_path(label)
        config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError(f"ok-cosmic.{label}.json 须为项目配置对象")
    meta = config.get("meta", {})
    origin = site_origin(meta.get("apiUrl"))
    if not origin:
        raise ValueError(f"项目 {label} 平台地址未配置或无效")
    account_id = str(meta.get("auth", {}).get("accountId") or "")
    setting = environment.setting_name("ACCOUNT_ID")
    configured = os.environ.get(setting, "").strip()
    if account_id and configured and account_id != configured:
        raise ValueError(f"{label} 数据中心账号标识与项目配置不一致")
    account_id = account_id or configured
    if not account_id.isascii() or not account_id.isdecimal():
        raise ValueError(f"请核对 {label} 的 meta.auth.accountId 或 {setting}")
    other = "prod" if label == "dev" else "dev"
    other_meta = read_counterpart_config(other).get("meta", {})
    other_account = str(other_meta.get("auth", {}).get("accountId") or "")
    if not other_account:
        other_account = os.environ.get(environment.setting_name("ACCOUNT_ID", other), "").strip()
    if origin == site_origin(other_meta.get("apiUrl")) and account_id.lstrip("0") == other_account.lstrip("0"):
        raise ValueError("两个环境的平台站点及数据中心重复，请核对项目环境配置")
    return config, origin, account_id


def dev_settings(config=None):
    if environment.selected != "dev":
        raise ValueError("此兼容入口要求选择 dev；共用入口为 platform_settings")
    return platform_settings(config)


def production_platform_settings():
    if environment.selected != "prod":
        raise ValueError("此兼容入口要求选择 prod；共用入口为 platform_settings")
    return platform_settings()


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
        "KINGDEE_METADATA_SCRIPTS", environment.companion("kingdee-metadata-analyzer") / "scripts"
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
    # 比对实际连接的库，包括从当前环境的路由映射选出的业务库。
    database = config["metadataAnalyzer"]["database"]
    if password_env := database.get("passwordEnv"):
        environment.secret_env_name(password_env, "DB_PASSWORD")
    if dbname is not None:
        database["dbname"] = dbname
    check_environment(config)
    if isinstance(dbname, RoutedDatabase):
        route = dbname.route
        if environment.profile()["dbRoutes"].get(route) != dbname:
            raise ValueError("当前环境的数据库路由不匹配")
        key = environment.setting_name(route.upper() + "_DB_HOSTS")
        local = helper.read_dotenv(environment.PROJECT_ROOT / ".env")
        hosts = [host.strip() for host in (local.get(key) or "").split(",")]
        if not all(hosts):
            raise ValueError(f"请在当前工程 .env 配置 {key}，不回退到元数据库节点")
        database["dbname"] = str(dbname)
        for host in hosts:
            database["host"] = host
            check_environment(config)
        database["host"] = ",".join(hosts)
    from db_connection import MetadataDbConnectionError
    try:
        connection = helper.connect_metadata_db(config, path)
    except MetadataDbConnectionError:
        if not isinstance(dbname, RoutedDatabase):
            raise
        raise ValueError(f"{environment.selected.upper()} 路由 {dbname.route} 独立数据库连接失败，未回退到元数据库") from None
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


def metadata_state(form, entity, *, design_only=False):
    with cursor() as query:
        return {
            key: read_state(query, table, number, design)
            for key, table, number, design in (
                ("form", "t_meta_formdesign", form, True),
                ("entity", "t_meta_entitydesign", entity, True),
                ("runtime_form", "t_meta_form", form, False),
                ("runtime_entity", "t_meta_entity", entity, False),
            ) if design or not design_only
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
