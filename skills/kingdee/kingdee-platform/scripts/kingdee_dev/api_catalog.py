"""Import and exercise one reviewed queryOpenApi definition using an existing application."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import environment
from api_catalog_dts import invalid_constant, read_definition, unique_object
from database import SKILL_ROOT, cursor, dev_settings, production_platform_settings, route_database
from runner import invoke


CLIENT_SKILL = Path(os.environ.get("KINGDEE_OPENAPI_CLIENT_SKILL", SKILL_ROOT.parent / "kingdee-openapi-client"))
CLIENT = CLIENT_SKILL.expanduser() / "scripts" / "kingdee_openapi.py"


def add_api_catalog_command(commands):
    menu = commands.add_parser("api-catalog", help="临时登记并核验 queryOpenApi，结束后恢复原状态")
    parser = menu.add_subparsers(dest="mode", required=True).add_parser("verify")
    parser.add_argument("--dts", type=Path, required=True, help="已核验的单一 queryOpenApi 原包")
    parser.add_argument("--config", type=Path, required=True, help="现有增强型测试应用的私有 JSON")
    parser.add_argument("--name", required=True, help="另一条已登记 API 的完整名称")
    parser.add_argument("--expected-path", required=True, help="与该名称对应的登记路径，仅用于对照")
    parser.add_argument("--token-header", choices=("accesstoken", "access_token"), default="accesstoken")
    parser.add_argument("--insecure", action="store_true", help="仅对已获准的认证和清单 HTTPS 请求跳过证书校验")
    parser.add_argument("--db-route", choices=("eip", "sys"), help="项目已配置的 OpenAPI 登记库路由")
    parser.add_argument("--task-space", type=int, help="在自己的 ego-browser 任务空间另开临时页")
    parser.add_argument("--timeout", type=int, default=90, help="单次平台动作组的超时秒数")
    parser.set_defaults(verify_timeout=0, handler=verify_catalog)


def emit(step, **values):
    print(json.dumps({"step": "api-catalog-" + step, "environment": environment.selected, **values}, ensure_ascii=False), flush=True)


def app_code(path):
    _, origin, account = production_platform_settings() if environment.selected == "prod" else dev_settings()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536 or (
            os.name == "posix" and path.stat().st_mode & 0o077):
        raise ValueError("请使用独立的私有配置文件")
    config = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object, parse_constant=invalid_constant)
    if (not isinstance(config, dict) or config.get("base_url") != origin + "/ierp" or
            config.get("accountId") != account or not isinstance(config.get("client_id"), str) or
            not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", config["client_id"])):
        raise ValueError("应用配置与当前站点、数据中心或应用编码不匹配")
    return config["client_id"]


@dataclass(frozen=True)
class State:
    app: str
    owner: str
    registration: dict | None
    grant: str | None
    links: int
    grant_verified: bool = False


def read_state(code, api, database):
    with cursor(database) as query:
        query.execute("""
            SELECT a.fid::text AS app, a.fcreatorid::text AS owner, g.fentryid::text AS grant,
                   g.fapiserviceid::text AS target,
                   (a.xmin = g.xmin AND a.fmodifierid = a.fcreatorid) AS grant_verified
            FROM public.t_open_3rdapps a LEFT JOIN public.t_open_3rdappsapis g ON g.fid=a.fid
            WHERE a.fnumber=%s AND a.fenable='1' AND a.fallowallapi='0' AND a.fisenhancetoken='1'
              AND a.fisagencyuser='1' LIMIT 2
        """, (code,))
        apps = query.fetchall()
        if len(apps) != 1 or (apps[0]["grant"] and apps[0]["target"] != api["id"]):
            raise ValueError("仅支持无授权或只授权该清单的独立增强型测试应用")
        app = apps[0]
        query.execute("""
            SELECT s.fid::text AS id, s.fnumber AS code, s.furlformat AS route, s.fname AS name,
                   s.fstatus AS status, s.fenable AS enabled, s.xmin::text AS revision,
                   s.fcreatorid::text AS creator, s.fmodifierid::text AS modifier,
                   s.fhttpmethod AS method, s.fversion AS version, s.foperation AS operation,
                   s.fbizobject AS entity, s.fapiservicetype AS mode, s.fallowguest AS guest,
                   trim(concat(s.fplugin,s.fclassname,s.fmethodname,s.fprescript,s.fprescript_tag)) <> '' AS custom,
                   (SELECT count(*) FROM public.t_open_apiheaderentry WHERE fid=s.fid) AS headers,
                   (SELECT count(*) FROM public.t_open_apirespentry WHERE fid=s.fid) AS responses,
                   (SELECT count(*) FROM public.t_open_apibodyentry WHERE fid=s.fid) AS inputs,
                   (SELECT count(*) FROM public.t_open_apiqueryfilter WHERE fid=s.fid) AS filters
            FROM public.t_open_apiservice s
            WHERE s.fid=%s OR lower(s.fnumber)=lower(%s) OR lower(s.furlformat) LIKE %s
               OR lower(s.fmethodname)=lower(%s) LIMIT 2
        """, (api["id"], api["code"], "%/queryopenapi", api["code"]))
        rows = query.fetchall()
        if len(rows) > 1:
            raise ValueError("清单登记存在冲突，未覆盖")
        query.execute("SELECT count(*) AS n FROM public.t_open_3rdappsapis WHERE fapiserviceid=%s", (api["id"],))
        return State(app["app"], app["owner"], dict(rows[0]) if rows else None, app["grant"],
                     query.fetchone()["n"], bool(app["grant_verified"]))


def matches(row, api, disabled=False):
    expected = dict({k: v for k, v in api.items() if k != "sha256"}, method="1", version="2",
                    operation="query", entity="openapi_scriptapi", mode="0",
                    status="D" if disabled else "C", enabled="0" if disabled else "1", guest="0", custom=False)
    return bool(row and all(row.get(k) == v for k, v in expected.items()))


def reference_api(name, path, api, database):
    if (not name.strip() or not name.isprintable() or len(name) > 256 or "*" in name or "%" in name
            or path == api["route"] or not re.fullmatch(r"/v[12](?:/[A-Za-z0-9_][A-Za-z0-9_.-]*){2,}", path)
            or len(path) > 512):
        raise ValueError("请指定另一条已登记 API 的完整名称和路径")
    with cursor(database) as query:
        query.execute("""
            SELECT s.fhttpmethod AS method,s.fversion AS version,
                   (SELECT count(*) FROM public.t_open_apiheaderentry WHERE fid=s.fid) AS headers,
                   (SELECT count(*) FROM public.t_open_apirespentry WHERE fid=s.fid) AS responses
            FROM public.t_open_apiservice s WHERE s.furlformat=%s AND s.fname=%s
                AND s.fenable='1' AND s.fstatus='C' AND s.fid<>%s LIMIT 2
        """, (path, name, api["id"]))
        rows = query.fetchall()
    if len(rows) != 1 or not all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,32}", rows[0][k] or "") for k in ("method", "version")):
        raise ValueError("未找到唯一、已发布并启用的对照登记")
    return rows[0]


def run_client(args, api, expected, target):
    if app_code(args.config) != args.app_code or sha256(args.config.read_bytes()).digest() != args.config_digest:
        raise ValueError("认证配置已发生变化")
    command = [sys.executable, str(CLIENT), "catalog-check", "--config", str(args.config),
               "--path", api["route"], "--token-header", args.token_header,
               "--expect-method-code", expected["method"], "--expect-version-code", expected["version"]]
    if args.insecure:
        command.append("--insecure")
    if target == "reference":
        command += ["--name", args.name, "--expected-path", args.expected_path]
    try:
        result = subprocess.run(command, capture_output=True, timeout=60)
        report = json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        raise ValueError("未收到清单客户端的有效验收结果") from None
    catalog = report.get("catalog", {})
    passed = (result.returncode == 0 and report.get("status") == "pass" and catalog.get("status") == "pass"
              and catalog.get("matched_rows") == 1 and catalog.get("coverage") == "complete"
              and all((catalog.get(key) or 0) == expected[source] for key, source in
                      (("header_count", "headers"), ("response_count", "responses"))))
    emit("check", target=target, passed=passed, catalog=catalog, reason=report.get("reason"))
    if not passed:
        raise ValueError("清单查询或独立登记比对未通过")


class CatalogVerification:
    def __init__(self, args, code, api):
        self.args, self.code, self.api = args, code, api
        self.before = read_state(code, api, args.database)
        self.created = self.granted = None

    def current(self):
        state = read_state(self.code, self.api, self.args.database)
        if (state.app, state.owner) != (self.before.app, self.before.owner):
            raise ValueError("测试应用身份发生变化")
        return state

    def change(self, operation):
        context = {"entity": "third_app", "code": self.code, "appId": self.before.app,
                   "ownerId": self.before.owner, "api": self.api, "operation": operation,
                   "grantId": self.granted, "entries": [{"entity": "openapi_apilist"}]}
        upload = {"path": str(self.args.dts), "sha256": self.api["sha256"]} if operation == "import" else {}
        events = invoke("api-catalog", self.args.timeout, context=context, taskSpaceId=self.args.task_space, **upload)
        receipts = [e for e in events if e.get("step") == "api-catalog-action" and e.get("action") == operation]
        if len(receipts) != 1 or receipts[0].get("passed") is not True:
            raise ValueError("平台未确认本次清单变更")
        return receipts[0]

    def prepare(self):
        current = self.current()
        if current != self.before:
            raise ValueError("清单或授权在预检后发生变化")
        if not current.registration:
            receipt = self.change("import")
            current = self.current()
            if ([receipt.get(k) for k in ("imported", "failed", "ignored")] != [1, 0, 0] or
                    not matches(current.registration, self.api) or current.links or
                    current.registration["creator"] != current.owner or current.registration["modifier"] != current.owner):
                raise ValueError("清单导入或归属未确认")
            self.created = current.registration
        if not current.grant:
            receipt = self.change("grant")
            after = self.current()
            if (not after.grant or not after.grant_verified or "grantHash" not in receipt
                    or receipt["grantHash"] not in (None, sha256(after.grant.encode()).hexdigest())
                    or after.registration != current.registration or after.links != current.links + 1):
                raise ValueError("本次授权分录与回读不匹配")
            self.granted = after.grant
        return current.registration

    def restore(self):
        current = None
        restored = False

        def apply(operation):
            nonlocal current
            current = None
            try:
                self.change(operation)
            finally:
                current = self.current()

        try:
            current = self.current()
            if self.granted and current.grant == self.granted and current.grant_verified:
                apply("revoke")
            # Never delete an ignored import, a modified replacement or an API now used by other apps.
            if self.created and current.registration == self.created and not current.grant and not current.links:
                apply("disable")
                if (not current.links and not current.grant and matches(current.registration, self.api, disabled=True)
                        and current.registration["creator"] == current.owner == current.registration["modifier"]):
                    apply("delete")
            restored = current == self.before
            if not restored:
                raise ValueError("清单或授权未恢复，保留发生冲突或归属未确认的记录")
        finally:
            emit("cleanup", created=bool(self.created), granted=bool(self.granted), restored=restored,
                 registered=bool(current.registration) if current else None, authorized=bool(current.grant) if current else None)


def verify_catalog(args):
    if args.env not in {"dev", "prod"} or args.env != environment.selected:
        raise ValueError("清单临时登记仅支持当前工程的目标环境")
    if args.task_space is not None and args.task_space < 1:
        raise ValueError("任务空间须为正整数")
    args.dts, args.config = args.dts.expanduser().absolute(), args.config.expanduser().absolute()
    api = read_definition(args.dts)
    if not CLIENT.is_file():
        raise ValueError("请安装 kingdee-openapi-client 或设置 KINGDEE_OPENAPI_CLIENT_SKILL")
    code = args.app_code = app_code(args.config)
    args.config_digest = sha256(args.config.read_bytes()).digest()
    default_route = "eip" if "eip" in environment.profile().get("dbRoutes", {}) else "sys"
    args.database = route_database(args.db_route or default_route)
    ref = reference_api(args.name, args.expected_path, api, args.database)
    run = CatalogVerification(args, code, api)
    before = run.before
    emit("preflight", registered=bool(before.registration), authorized=bool(before.grant), sha256=api["sha256"])
    if ((before.registration and not matches(before.registration, api))
            or (not before.registration and (before.links or before.grant))):
        raise ValueError("已有登记与清单定义不符，已保留原状态")
    app = invoke("api-app", args.timeout, taskSpaceId=args.task_space,
                 context={"entity": "third_app", "code": code, "operation": "show", "output": str(args.config)})
    results = [e for e in app if e.get("step") == "api-app-readback"]
    if (len(results) != 1 or results[0].get("code") != code or results[0].get("passed") is not True
            or results[0].get("configMatch") is not True or results[0].get("expiryStatus") != "future"):
        raise ValueError("测试应用与私有配置不匹配或已过期")
    try:
        registration = run.prepare()
        run_client(args, api, registration, "self")
        run_client(args, api, ref, "reference")
    finally:
        run.restore()
    return 0
