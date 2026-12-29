"""Manage native DEV microservice API registrations."""
import json
import os

import environment
from pathlib import Path
import re

from database import route_database, cursor
from runner import export_integration_resource, invoke
from webapi import read_integration_api_logs
from webapi_category import enabled_category
from webapi_history import add_api_history_commands, compare_webapi_history, restore_webapi_history, webapi_history
from webapi_transfer import add_dts_import_options, export_registered_api_zip, webapi_import_dts, webapi_import_results


ENTITY = "isc_apic_mservice"
SERVICE_TYPES = {"bos", "biz", "isv"}
PARAMETER_TYPES = {"string", "int", "decimal", "datetime", "long", "boolean", "double", "STRUCT", "ENTRIES", "ARRAY", "Set"}
SWITCHES = {"record_log", "auth_required", "not_publish", "disable_trace", "check_param_type"}
REQUIRED = {"name": 100, "cloudid": 200, "appid": 50, "service_name": 100, "method": 60}
OPTIONAL = {"remark": 200, "in_digest": 100, "out_digest": 100, "namespace": 255, "wsinputparam": 150, "wsoutputparam": 150}


def add_mservice_api_command(commands):
    menu = commands.add_parser("mservice-api", help="配置、测试和验收所选环境的苍穹微服务登记")
    modes = menu.add_subparsers(dest="mode", required=True)
    for mode in ("create", "show", "enable", "disable", "test", "document", "export", "export-zip", "import-dts",
                 "import-results", "logs"):
        parser = modes.add_parser(mode)
        parser.add_argument("code", help="微服务登记编码")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(handler=run_mservice_api, verify_timeout=0)
    modes.choices["create"].add_argument("config", type=Path, help="登记配置 JSON，包含服务定位和有序参数")
    modes.choices["show"].add_argument("--platform", action="store_true", help="同时重新打开原生登记校对字段和分录")
    modes.choices["document"].add_argument("--output", type=Path, help="PDF 输出路径，省略时校验后丢弃")
    modes.choices["export"].add_argument("--output", type=Path, help="DTS 输出路径，省略时校验后丢弃")
    modes.choices["export-zip"].add_argument("--output", type=Path, help="ZIP 输出路径，省略时校验后丢弃")
    modes.choices["logs"].add_argument("--limit", type=int, default=20, help="最多读取 1 至 100 条调用日志")
    add_dts_import_options(modes)
    add_api_history_commands(modes, run_mservice_api)
    tester = modes.choices["test"]
    tester.add_argument("--input", type=Path, required=True, help="原生测试请求 JSON")
    tester.add_argument("--password-env", help="集成测试密码变量，默认取所选环境的 ISCB_TEST_PASSWORD")
    expectation = tester.add_mutually_exclusive_group(required=True)
    expectation.add_argument("--expect-json", type=Path, help="响应应包含的 JSON 字段和值")
    expectation.add_argument("--expect-error", help="原生错误应包含的文本")


def entry_rows(config, grid):
    rows = config.get(grid, [])
    if not isinstance(rows, list):
        raise ValueError(f"{grid} 需要提供按原生顺序排列的参数数组")
    seen = set()
    result = []
    for index, row in enumerate(rows, 1):
        location = f"{grid} 第 {index} 行"
        if not isinstance(row, dict) or row.keys() - {"field", "type", "description"}:
            raise ValueError(f"{location} 包含未知配置项")
        field, kind, description = row.get("field"), row.get("type"), row.get("description", "")
        if not isinstance(field, str) or not 1 <= len(field) <= 150 or field != field.strip() or field in seen:
            raise ValueError(f"{location} 的参数名为空、重复、超长或包含首尾空格")
        if not isinstance(kind, str) or kind not in PARAMETER_TYPES:
            raise ValueError(f"{location} 的参数类型未在原生表单登记")
        if not isinstance(description, str) or len(description) > 250:
            raise ValueError(f"{location} 的参数描述需要提供不超过 250 个字符的字符串")
        seen.add(field)
        result.append({"field": field, "type": kind, "description": description})
    return result


def definition(path):
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    allowed = REQUIRED.keys() | OPTIONAL.keys() | SWITCHES | {"service_type", "openapi_version", "category", "inputs", "outputs"}
    if not isinstance(config, dict) or config.keys() - allowed:
        raise ValueError("微服务登记配置包含未知字段")
    service_type = config.get("service_type")
    if not isinstance(service_type, str) or service_type not in SERVICE_TYPES:
        raise ValueError("service_type 需要提供 bos、biz 或 isv")
    version = config.get("openapi_version", "2")
    if version not in ("1", "2"):
        raise ValueError("openapi_version 需要提供字符串 1 或 2")
    fields = {"service_type": service_type, "openapi_version": version, "not_publish": True}
    for key, limit in REQUIRED.items():
        value = config.get(key)
        if not isinstance(value, str) or not value.strip() or value.strip() != value or len(value) > limit:
            raise ValueError(f"{key} 需要提供不超过 {limit} 个字符且没有首尾空格的值")
        fields[key] = value
    for key in config.keys() & OPTIONAL.keys():
        value = config[key]
        if not isinstance(value, str) or len(value) > OPTIONAL[key]:
            raise ValueError(f"{key} 需要提供原生长度限制内的字符串")
        fields[key] = value
    for key in config.keys() & SWITCHES:
        if not isinstance(config[key], bool):
            raise ValueError(f"{key} 需要提供布尔值")
        fields[key] = config[key]
    category = config.get("category")
    if "category" in config and (not isinstance(category, str) or not category.strip()):
        raise ValueError("category 需要提供已启用的所选环境的分类编码")
    entries = {grid: entry_rows(config, grid) for grid in ("inputs", "outputs")}
    return fields, entries, enabled_category(category) if category else None


def read_mservice_api(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT m.fid::text AS id, m.fnumber AS code, coalesce(l.fname,m.fname) AS name,
                   trim(m.fenable) AS enabled, trim(m.fstatus) AS status, m.fcategory::text AS category_id,
                   c.fnumber AS category, trim(m.fservice_type) AS service_type, trim(m.fcloudid) AS cloudid,
                   trim(m.fappid) AS appid, trim(m.fservice_name) AS service_name, trim(m.fmethod) AS method,
                   coalesce(nullif(m.fdescription,' '),'') AS remark, m.frecord_log = '1' AS record_log,
                   m.fauth_required = '1' AS auth_required, m.fnot_publish = '1' AS not_publish,
                   m.fdisable_trace = '1' AS disable_trace, m.fcheck_param_type = '1' AS check_param_type,
                   coalesce(nullif(m.fin_digest,' '),'') AS in_digest, coalesce(nullif(m.fout_digest,' '),'') AS out_digest,
                   coalesce(nullif(m.fnamespace,' '),'') AS namespace, coalesce(nullif(m.fwsinputparam,' '),'') AS wsinputparam,
                   coalesce(nullif(m.fwsoutputparam,' '),'') AS wsoutputparam, trim(m.fopenapi_version) AS openapi_version
            FROM public.t_iscb_mservice_api m
            LEFT JOIN public.t_iscb_mservice_api_l l ON l.fid = m.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_isc_schema_category c ON c.fid = m.fcategory
            WHERE m.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
        if len(rows) > 1:
            raise ValueError("微服务登记编码没有唯一匹配")
        if not rows:
            return None
        record = dict(rows[0])
        query.execute("""
            SELECT finput_field AS field, trim(finput_data_type) AS type,
                   coalesce(nullif(finput_description,' '),'') AS description
            FROM public.t_iscb_mservice_api_in WHERE fid = %s ORDER BY fseq,fentryid
        """, (record["id"],))
        record["inputs"] = [dict(row) for row in query.fetchall()]
        query.execute("""
            SELECT foutput_field AS field, trim(foutput_data_type) AS type,
                   coalesce(nullif(foutput_description,' '),'') AS description
            FROM public.t_iscb_mservice_api_out WHERE fid = %s ORDER BY fseq,fentryid
        """, (record["id"],))
        record["outputs"] = [dict(row) for row in query.fetchall()]
    return record


def run_mservice_api(args):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_/-]{0,99}", args.code):
        raise ValueError("微服务登记编码须为 1 至 100 位英文字母、数字、下划线、斜杠或连字符")
    if args.mode == "import-dts":
        return webapi_import_dts(args, read_mservice_api, entity=ENTITY, prefix="mservice-api")
    if args.mode == "import-results":
        return webapi_import_results(args, entity=ENTITY, prefix="mservice-api")
    record = read_mservice_api(args.code)
    if args.mode == "create":
        if record:
            raise ValueError("平台已有同编码的微服务登记")
        fields, entries, category = definition(args.config)
        invoke("mservice-api-create", args.timeout, context={"entity": ENTITY, "code": args.code, "fields": fields,
                                                           "entries": entries, "category": category})
        record = read_mservice_api(args.code)
        if not record:
            raise ValueError("平台未回读到已保存的微服务登记")
        expected = {**fields, **entries, "category": category["code"] if category else None}
        mismatch = [key for key, value in expected.items() if record.get(key) != value]
        if mismatch:
            raise ValueError("微服务登记回读与配置不一致：" + "、".join(mismatch))
    if not record:
        raise ValueError("平台未找到指定的微服务登记")
    info = {"entity": ENTITY, "code": args.code, "id": record["id"]}
    if args.mode == "history":
        return webapi_history(args, record, entity=ENTITY, prefix="mservice-api")
    if args.mode == "history-compare":
        return compare_webapi_history(args, record, entity=ENTITY, prefix="mservice-api")
    if args.mode == "history-restore":
        return restore_webapi_history(args, record, entity=ENTITY, prefix="mservice-api")
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, ENTITY, record["id"], args.code)
    if args.mode == "export-zip":
        return export_registered_api_zip(args, record, entity=ENTITY, prefix="mservice-api")
    if args.mode == "logs":
        logs = read_integration_api_logs(record["id"], args.limit)
        print(json.dumps({"step": "mservice-api-execution-logs", "code": args.code, "logs": logs}, ensure_ascii=False))
        return 0
    if args.mode == "document":
        output = args.output.absolute() if args.output else None
        if output and (output.suffix.lower() != ".pdf" or not output.parent.is_dir() or os.path.lexists(output)):
            raise ValueError("请指定存在的目录和未被占用的 PDF 文件名")
        invoke("mservice-api-document", args.timeout, context=info, output=str(output) if output else None)
        return 0
    if args.mode == "test":
        password_key = environment.secret_env_name(getattr(args, "password_env", None), "ISCB_TEST_PASSWORD")
        password = os.environ.get(password_key)
        if args.expect_json and not password:
            raise ValueError(f"原生测试需要通过环境变量 {password_key} 提供集成测试密码")
        if args.expect_error is not None and not args.expect_error.strip():
            raise ValueError("--expect-error 需要提供预期错误文本")
        test_input = json.loads(args.input.read_text(encoding="utf-8-sig"))
        expected = json.loads(args.expect_json.read_text(encoding="utf-8-sig")) if args.expect_json else None
        invoke("mservice-api-test", args.timeout, context={**info, "testInput": test_input, "testPassword": password,
               "expected": expected, "expectedError": args.expect_error})
        return 0
    if args.mode == "show" and args.platform:
        fields = {key: record[key] for key in REQUIRED.keys() | OPTIONAL.keys() | SWITCHES | {"service_type", "openapi_version"}}
        invoke("mservice-api-show", args.timeout, context={**info, "fields": fields,
               "entries": {key: record[key] for key in ("inputs", "outputs")}})
    if args.mode in {"enable", "disable"}:
        desired = "1" if args.mode == "enable" else "0"
        if record["enabled"] != desired:
            invoke("mservice-api-status", args.timeout, context={**info, "action": args.mode})
            record = read_mservice_api(args.code)
            if not record or record["id"] != info["id"] or record["enabled"] != desired:
                raise ValueError("微服务登记的使用状态未回读到预期值")
    print(json.dumps({"step": "mservice-api-readback", **record}, ensure_ascii=False))
    return 0
