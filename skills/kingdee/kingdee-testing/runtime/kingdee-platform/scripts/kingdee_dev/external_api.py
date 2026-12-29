"""Manage native external-system API registrations in the configured DEV environment."""
import json
import os

import environment
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from custom_api import PARAMETER_TYPES, SWITCHES as CUSTOM_SWITCHES, TEXT_LIMITS, parameter_rows
from database import route_database, cursor
from runner import export_integration_resource, invoke
from webapi import read_integration_api_logs
from webapi_category import add_api_classify_command, classify_webapis, enabled_category
from webapi_history import add_api_history_commands, compare_webapi_history, restore_webapi_history, webapi_history
from webapi_transfer import add_dts_import_options, export_registered_api_zip, parse_webapi_dts, webapi_import_dts, webapi_import_results


ENTITY = "isc_apic_for_external_api"
PREFIX = "external-api"
SWITCHES = CUSTOM_SWITCHES | {"check_param_type"}
CODE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_/-]{0,99}")


def add_external_api_command(commands):
    menu = commands.add_parser(PREFIX, help="配置、测试和验收所选环境的外部系统 API 登记")
    modes = menu.add_subparsers(dest="mode", required=True)
    for mode in ("create", "show", "enable", "disable", "test", "document", "export", "export-zip", "import-dts",
                 "import-results", "logs"):
        parser = modes.add_parser(mode)
        parser.add_argument("code", help="外部系统 API 登记编码")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(handler=run_external_api, verify_timeout=0)
    modes.choices["create"].add_argument("config", type=Path, help="包含数据源、接口标识和有序参数的登记 JSON")
    modes.choices["show"].add_argument("--platform", action="store_true", help="重载原生表单并校对登记字段和分录")
    document = modes.choices["document"]
    document.add_argument("--format", choices=("pdf", "word"), default="pdf", help="PDF 或原生 Word XML")
    document.add_argument("--output", type=Path, help="PDF 或 XML 保存路径，省略时校验后丢弃")
    modes.choices["export"].add_argument("--output", type=Path, help="DTS 保存路径，省略时校验后丢弃")
    modes.choices["export-zip"].add_argument("--output", type=Path, help="ZIP 保存路径，省略时校验后丢弃")
    modes.choices["logs"].add_argument("--limit", type=int, default=20, help="最多读取 1 至 100 条调用记录")
    copy = modes.add_parser("copy", help="原生复制登记，副本保持停用且不发布")
    copy.add_argument("source_code", help="源登记编码")
    copy.add_argument("code", help="副本登记编码")
    copy.add_argument("--name", help="副本名称，省略时沿用源登记")
    copy.add_argument("--service", help="副本接口标识，省略时沿用源登记")
    copy.add_argument("--timeout", type=int, default=65)
    copy.set_defaults(handler=run_external_api, verify_timeout=0)
    add_dts_import_options(modes)
    add_api_history_commands(modes, run_external_api)
    add_api_classify_command(modes, run_external_api)
    tester = modes.choices["test"]
    tester.add_argument("--input", type=Path, required=True, help="原生 API 测试的请求 JSON")
    tester.add_argument("--password-env", help="集成测试密码变量，默认取所选环境的 ISCB_TEST_PASSWORD")
    expectation = tester.add_mutually_exclusive_group(required=True)
    expectation.add_argument("--expect-json", type=Path, help="响应应包含的 JSON 字段和值")
    expectation.add_argument("--expect-error", help="原生错误应包含的文本")


def external_source(code):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fid::text AS id, fnumber AS code FROM public.t_isc_datasource WHERE fnumber = %s LIMIT 2",
                      (code,))
        rows = query.fetchall()
    if len(rows) != 1:
        raise ValueError("平台数据源编码没有唯一匹配")
    return dict(rows[0])


def registration_text(key, value, limit):
    if not isinstance(value, str) or not 1 <= len(value) <= limit or value.strip() != value or re.search(r"[\x00-\x1f\x7f]", value):
        raise ValueError(f"{key} 需要提供不超过 {limit} 个字符且没有首尾空格的值")
    return value


def external_definition(path):
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    allowed = {"name", "source", "service", "category", "inputs", "outputs"} | SWITCHES | TEXT_LIMITS.keys()
    if not isinstance(config, dict) or config.keys() - allowed:
        raise ValueError("外部系统 API 配置含未知字段")
    fields = {"not_publish": True, "openapi_version": "2"}
    for key, limit in {"name": 100, "service": 255}.items():
        fields[key] = registration_text(key, config.get(key), limit)
    for key in config.keys() & TEXT_LIMITS.keys():
        if not isinstance(config[key], str) or len(config[key]) > TEXT_LIMITS[key]:
            raise ValueError(f"{key} 需要提供原生长度限制内的字符串")
        fields[key] = config[key]
    if fields["openapi_version"] not in {"1", "2"}:
        raise ValueError("openapi_version 需要提供字符串 1 或 2")
    for key in config.keys() & SWITCHES:
        if not isinstance(config[key], bool):
            raise ValueError(f"{key} 需要提供布尔值")
        fields[key] = config[key]
    source = config.get("source")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source 需要提供所选环境的数据源编码")
    category = config.get("category")
    if "category" in config and (not isinstance(category, str) or not category.strip()):
        raise ValueError("category 需要提供已启用的所选环境的分类编码")
    entries = {grid: parameter_rows(config, grid, parameter_types=PARAMETER_TYPES - {"string2"}, text_limit=500, description_required=True)
               for grid in ("inputs", "outputs")}
    return fields, entries, external_source(source), enabled_category(category) if category else None


def read_external_api(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT a.fid::text AS id, a.fnumber AS code, coalesce(l.fname,a.fname) AS name,
                   trim(a.fenable) AS enabled, trim(a.fpub_status) AS publish_status,
                   d.fnumber AS source, a.fdata_source_id::text AS source_id,
                   c.fnumber AS category, a.fschema_category::text AS category_id, trim(a.fservice_url) AS service,
                   coalesce(nullif(a.fdescription,' '),'') AS description, a.frecord_log = '1' AS record_log,
                   a.fauth_required = '1' AS auth_required, a.fnot_publish = '1' AS not_publish,
                   a.fdisable_trace = '1' AS disable_trace, a.fcheck_param_type = '1' AS check_param_type,
                   a.fomit_empty_params = '1' AS omit_empty_params, trim(a.fopenapi_version) AS openapi_version,
                   coalesce(nullif(a.fin_digest,' '),'') AS in_digest, coalesce(nullif(a.fout_digest,' '),'') AS out_digest,
                   coalesce(nullif(a.fnamespace,' '),'') AS namespace, coalesce(nullif(a.fwsinputparam,' '),'') AS wsinputparam,
                   coalesce(nullif(a.fwsoutputparam,' '),'') AS wsoutputparam
            FROM public.t_iscb_external_api a
            LEFT JOIN public.t_iscb_external_api_l l ON l.fid = a.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_isc_datasource d ON d.fid = a.fdata_source_id
            LEFT JOIN public.t_isc_schema_category c ON c.fid = a.fschema_category
            WHERE a.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
        if len(rows) > 1:
            raise ValueError("平台外部系统 API 编码没有唯一匹配")
        if not rows:
            return None
        record = dict(rows[0])
        query.execute("""
            SELECT finput_field AS field, trim(finput_data_type) AS type, finput_is_array = '1' AS array,
                   frequired = '1' AS required, coalesce(nullif(finput_description,' '),'') AS description,
                   coalesce(nullif(fdefault_value,' '),'') AS "default"
            FROM public.t_iscb_external_api_in WHERE fid = %s ORDER BY fseq,fentryid
        """, (record["id"],))
        record["inputs"] = [dict(row) for row in query.fetchall()]
        query.execute("""
            SELECT foutput_field AS field, trim(foutput_data_type) AS type, foutput_is_array = '1' AS array,
                   coalesce(nullif(foutput_description,' '),'') AS description
            FROM public.t_iscb_external_api_out WHERE fid = %s ORDER BY fseq,fentryid
        """, (record["id"],))
        record["outputs"] = [dict(row) for row in query.fetchall()]
    return record


def copy_external_api(args):
    if args.source_code == args.code or not CODE.fullmatch(args.source_code):
        raise ValueError("请提供两个不同且有效的 API 登记编码")
    source = read_external_api(args.source_code)
    if not source:
        raise ValueError("平台未找到指定的源 API 登记")
    if read_external_api(args.code):
        raise ValueError("平台已有该副本编码，复制未提交")
    name = registration_text("name", source["name"] if args.name is None else args.name, 100)
    service = registration_text("service", source["service"] if args.service is None else args.service, 255)
    with TemporaryDirectory(prefix="kingdee-external-copy-") as directory:
        original = Path(directory, "source.dts")
        export_integration_resource(original, args.timeout, ENTITY, source["id"], source["code"], discard_after_verify=True)
        baseline = parse_webapi_dts(original.read_bytes(), source["code"], entity=ENTITY)
        translations = baseline["name"] if isinstance(baseline.get("name"), dict) else {}
        invoke(PREFIX + "-copy", args.timeout, context={"entity": ENTITY, "id": source["id"], "code": source["code"],
               "target": {"code": args.code, "name": {**translations, "zh_CN": name}, "service": service}})
        copied = read_external_api(args.code)
        if not copied or copied["id"] == source["id"]:
            raise ValueError("平台未回读到具有独立内码的外部系统 API 副本")
        expected = {**source, "id": copied["id"], "code": args.code, "name": name, "service": service,
                    "enabled": "0", "not_publish": True, "publish_status": ""}
        changes = [key for key, value in expected.items() if copied.get(key) != value]
        if changes:
            raise ValueError("平台副本回读与预期不一致：" + "、".join(changes))
        exported = Path(directory, "copy.dts")
        export_integration_resource(exported, args.timeout, ENTITY, copied["id"], copied["code"], discard_after_verify=True)
        definition = parse_webapi_dts(exported.read_bytes(), copied["code"], entity=ENTITY)
        if definition.get("is_publish") is not False or definition.get("name") != {**translations, "zh_CN": name}:
            raise ValueError("平台副本未回读到预期的开放状态与语言名称")
        for grid in ("inputs", "outputs"):
            if {row["id"] for row in baseline[grid]} & {row["id"] for row in definition[grid]}:
                raise ValueError("平台副本分录仍使用源登记内码")
    if read_external_api(args.source_code) != source:
        raise ValueError("平台复制期间源登记发生变化，请先回读核对")
    print(json.dumps({"step": PREFIX + "-copied", "source": args.source_code, "code": args.code, "id": copied["id"]},
                     ensure_ascii=False))
    return 0


def run_external_api(args):
    if args.mode == "classify":
        return classify_webapis(args, entity=ENTITY, prefix=PREFIX)
    if not CODE.fullmatch(args.code):
        raise ValueError("登记编码须为 1 至 100 位英文字母、数字、下划线、斜杠或连字符")
    if args.mode == "import-dts":
        return webapi_import_dts(args, read_external_api, entity=ENTITY, prefix=PREFIX)
    if args.mode == "import-results":
        return webapi_import_results(args, entity=ENTITY, prefix=PREFIX)
    if args.mode == "copy":
        return copy_external_api(args)
    record = read_external_api(args.code)
    if args.mode == "create":
        if record:
            raise ValueError("平台已有同编码的外部系统 API 登记")
        fields, entries, source, category = external_definition(args.config)
        invoke(PREFIX + "-create", args.timeout, context={"entity": ENTITY, "code": args.code, "fields": fields,
               "entries": entries, "source": source, "category": category})
        record = read_external_api(args.code)
        if not record:
            raise ValueError("平台未回读到已保存的外部系统 API")
        expected = {**fields, **entries, "source_id": source["id"], "category": category["code"] if category else None}
        mismatch = [key for key, value in expected.items() if record.get(key) != value]
        if mismatch:
            raise ValueError("平台外部系统 API 回读与配置不一致：" + "、".join(mismatch))
    if not record:
        raise ValueError("平台未找到指定外部系统 API")
    info = {"entity": ENTITY, "code": args.code, "id": record["id"]}
    if args.mode == "history":
        return webapi_history(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "history-compare":
        return compare_webapi_history(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "history-restore":
        return restore_webapi_history(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, ENTITY, record["id"], args.code)
    if args.mode == "export-zip":
        return export_registered_api_zip(args, record, entity=ENTITY, prefix=PREFIX)
    if args.mode == "logs":
        rows = read_integration_api_logs(record["id"], args.limit)
        print(json.dumps({"step": PREFIX + "-execution-logs", "code": args.code, "logs": rows}, ensure_ascii=False))
        return 0
    if args.mode == "document":
        output = args.output.absolute() if args.output else None
        suffix = ".xml" if args.format == "word" else ".pdf"
        if output and (output.suffix.lower() != suffix or not output.parent.is_dir() or os.path.lexists(output)):
            raise ValueError(f"请指定存在的目录和未被占用的 {suffix} 文件名")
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
        fields = {key: record[key] for key in {"name", "service"} | TEXT_LIMITS.keys() | SWITCHES}
        invoke(PREFIX + "-show", args.timeout, context={**info, "fields": fields,
               "source": {"id": record["source_id"], "code": record["source"]},
               "category": {"id": record["category_id"], "code": record["category"]} if record["category"] else None,
               "entries": {key: record[key] for key in ("inputs", "outputs")}})
    if args.mode in {"enable", "disable"}:
        desired = "1" if args.mode == "enable" else "0"
        if record["enabled"] != desired:
            invoke(PREFIX + "-status", args.timeout, context={**info, "action": args.mode})
            record = read_external_api(args.code)
            if not record or record["id"] != info["id"] or record["enabled"] != desired:
                raise ValueError("平台外部系统 API 使用状态未回读到预期值")
    print(json.dumps({"step": PREFIX + "-readback", **record}, ensure_ascii=False))
    return 0
