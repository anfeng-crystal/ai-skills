"""Manage DEV APIs backed by published native service flows."""
import json
import os

import environment
from pathlib import Path

from database import route_database, cursor
from external_api import CODE, registration_text
from resources import service_flow
from runner import export_integration_resource, invoke
from webapi import read_integration_api_logs
from webapi_category import enabled_category
from webapi_history import add_api_history_commands, compare_webapi_history, webapi_history
from webapi_transfer import add_dts_import_options, export_registered_api_zip, webapi_import_dts, webapi_import_results


ENTITY = "isc_apic_by_sf"
PREFIX = "flow-api"
SWITCHES = ("asyn", "auth_required", "disable_trace", "no_proc_inst", "not_publish", "record_log")
TEXT_LIMITS = {"description": 500, "in_digest": 100, "out_digest": 100, "namespace": 255,
               "wsinputparam": 150, "wsoutputparam": 150}


def add_flow_api_command(commands):
    command = commands.add_parser(PREFIX, help="登记、加载和测试所选环境的服务流程 API")
    modes = command.add_subparsers(dest="mode", required=True)
    for mode in ("create", "show", "enable", "disable", "test", "document", "export", "export-zip", "logs",
                 "import-dts", "import-results"):
        parser = modes.add_parser(mode)
        parser.add_argument("code", help="服务流程 API 登记编码")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(handler=run_flow_api, verify_timeout=0)
    modes.choices["create"].add_argument("config", type=Path, help="包含已发布流程编码和登记参数的 JSON")
    modes.choices["show"].add_argument("--platform", action="store_true", help="同时校验所选环境的表单和继承的出入参")
    for name in ("document", "export", "export-zip"):
        modes.choices[name].add_argument("--output", type=Path, help="省略路径时验证原生文件后丢弃")
    modes.choices["document"].add_argument("--format", choices=("pdf", "word"), default="pdf")
    modes.choices["logs"].add_argument("--limit", type=int, default=20)
    test = modes.choices["test"]
    test.add_argument("--input", required=True, type=Path, help="原生 API 测试的请求 JSON")
    test.add_argument("--password-env", help="集成测试密码变量，默认取所选环境的 ISCB_TEST_PASSWORD")
    expected = test.add_mutually_exclusive_group(required=True)
    expected.add_argument("--expect-json", type=Path)
    expected.add_argument("--expect-error")
    add_api_history_commands(modes, run_flow_api, restore=False)
    add_dts_import_options(modes)


def read_flow_api(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT a.fid::text AS id,a.fnumber AS code,l.fname AS name,a.fenable AS enabled,
                   a.fservice_flow_id::text AS flow_id,f.fnumber AS flow,c.fnumber AS category,
                   a.fgroupid::text AS category_id, trim(a.fopenapi_version) AS openapi_version,
                   a.fasyn = '1' AS asyn,
                   a.fauth_required = '1' AS auth_required,
                   a.fdisable_trace = '1' AS disable_trace,
                   a.fno_proc_inst='1' AS no_proc_inst,a.fnot_publish='1' AS not_publish,a.frecord_log='1' AS record_log,
                   coalesce(nullif(a.fdescription,' '),'') AS description,coalesce(nullif(a.fin_digest,' '),'') AS in_digest,
                   coalesce(nullif(a.fout_digest,' '),'') AS out_digest,coalesce(nullif(a.fnamespace,' '),'') AS namespace,
                   coalesce(nullif(a.fwsinputparam,' '),'') AS wsinputparam,coalesce(nullif(a.fwsoutputparam,' '),'') AS wsoutputparam
              FROM public.t_iscb_apic_by_sf a
              LEFT JOIN public.t_iscb_apic_by_sf_l l ON l.fid=a.fid AND l.flocaleid='zh_CN'
              LEFT JOIN public.t_isc_service_flow f ON f.fid=a.fservice_flow_id
              LEFT JOIN public.t_isc_schema_category c ON c.fid=a.fgroupid
             WHERE a.fnumber=%s LIMIT 2
        """, (code,))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("平台服务流程 API 登记编码没有唯一匹配")
    return dict(rows[0]) if rows else None


def flow_api_definition(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.keys() - {"name", "flow", "category", "openapi_version", *SWITCHES, *TEXT_LIMITS}:
        raise ValueError("服务流程 API 配置含未知字段")
    fields = {"name": registration_text("name", data.get("name"), 100), "not_publish": True,
              "openapi_version": data.get("openapi_version", "2")}
    if fields["openapi_version"] not in ("1", "2"):
        raise ValueError("openapi_version 需要提供字符串 1 或 2")
    for key in data.keys() & set(SWITCHES):
        if not isinstance(data[key], bool):
            raise ValueError(f"{key} 需要提供布尔值")
        fields[key] = data[key]
    for key in data.keys() & TEXT_LIMITS.keys():
        if not isinstance(data[key], str) or len(data[key]) > TEXT_LIMITS[key]:
            raise ValueError(f"{key} 需要提供不超过 {TEXT_LIMITS[key]} 个字符的字符串")
        fields[key] = data[key]
    flow = service_flow(registration_text("flow", data.get("flow"), 100))
    if flow["fis_released"] != "1" or flow["fenable"] != "1":
        raise ValueError("服务流程 API 需要选择已发布且启用的所选环境的流程")
    category = enabled_category(registration_text("category", data["category"], 100)) if "category" in data else None
    return fields, {"id": str(flow["fid"]), "code": flow["fnumber"]}, category


def create_flow_api(args, record):
    if record:
        raise ValueError("平台已有同编码的服务流程 API 登记")
    fields, flow, category = flow_api_definition(args.config)
    invoke(PREFIX + "-create", args.timeout, context={"entity": ENTITY, "code": args.code, "fields": fields,
           "flow": flow, "category": category})
    record = read_flow_api(args.code)
    if not record:
        raise ValueError("平台未回读到已保存的服务流程 API")
    expected = {**fields, "flow_id": flow["id"], "category": category["code"] if category else None}
    mismatch = [key for key, value in expected.items() if record.get(key) != value]
    if mismatch:
        raise ValueError("平台服务流程 API 回读与配置不一致：" + "、".join(mismatch))
    return record


def run_flow_api(args):
    if not CODE.fullmatch(args.code):
        raise ValueError("请输入准确的服务流程 API 登记编码")
    if args.mode == "import-dts":
        return webapi_import_dts(args, read_flow_api, entity=ENTITY, prefix=PREFIX)
    if args.mode == "import-results":
        return webapi_import_results(args, entity=ENTITY, prefix=PREFIX)
    record = read_flow_api(args.code)
    if args.mode == "create":
        record = create_flow_api(args, record)
    if not record:
        raise ValueError("平台未找到指定服务流程 API")
    info = {"entity": ENTITY, "code": args.code, "id": record["id"]}
    if args.mode == "history":
        return webapi_history(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "history-compare":
        return compare_webapi_history(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, ENTITY, record["id"], args.code)
    if args.mode == "export-zip":
        return export_registered_api_zip(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "logs":
        logs = read_integration_api_logs(record["id"], args.limit)
        print(json.dumps({"step": PREFIX + "-execution-logs", "code": args.code, "logs": logs}, ensure_ascii=False))
        return 0
    if args.mode == "document":
        output = args.output.absolute() if args.output else None
        expected = ".xml" if args.format == "word" else ".pdf"
        if output and (output.suffix.lower() != expected or not output.parent.is_dir() or os.path.lexists(output)):
            raise ValueError(f"请指定现有目录下尚未被占用的 {expected} 文件")
        invoke(PREFIX + "-document", args.timeout, context={**info, "documentFormat": args.format},
               output=str(output) if output else None)
        return 0
    if args.mode == "test":
        password_key = environment.secret_env_name(getattr(args, "password_env", None), "ISCB_TEST_PASSWORD")
        password = os.environ.get(password_key)
        if args.expect_json and not password:
            raise ValueError(f"平台原生测试需要通过环境变量 {password_key} 提供集成测试密码")
        if args.expect_error is not None and not args.expect_error.strip():
            raise ValueError("--expect-error 需要提供预期错误文本")
        request = json.loads(args.input.read_text(encoding="utf-8-sig"))
        expected = json.loads(args.expect_json.read_text(encoding="utf-8-sig")) if args.expect_json else None
        invoke(PREFIX + "-test", args.timeout, context={**info, "testInput": request, "testPassword": password,
               "expected": expected, "expectedError": args.expect_error})
        return 0
    if args.mode == "show" and args.platform:
        fields = {key: record[key] for key in {"name", "openapi_version", *SWITCHES, *TEXT_LIMITS}}
        flow = service_flow(record["flow"])
        invoke(PREFIX + "-show", args.timeout, context={**info, "fields": fields,
               "flow": {"id": record["flow_id"], "code": record["flow"]}, "parameters": flow["parameters"],
               "category": {"id": record["category_id"], "code": record["category"]} if record["category"] else None})
    if args.mode in {"enable", "disable"}:
        desired = "1" if args.mode == "enable" else "0"
        if record["enabled"] != desired:
            invoke(PREFIX + "-status", args.timeout, context={**info, "action": args.mode})
            record = read_flow_api(args.code)
            if not record or record["id"] != info["id"] or record["enabled"] != desired:
                raise ValueError("平台服务流程 API 使用状态未回读到预期值")
    print(json.dumps({"step": PREFIX + "-readback", **record}, ensure_ascii=False))
    return 0
