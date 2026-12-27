"""Save and verify native DEV custom API registrations."""
from hashlib import sha256
import json
import os

import environment
from pathlib import Path
import re

from database import route_database, cursor
from runner import export_integration_resource, invoke
from webapi import read_integration_api_logs
from webapi_category import enabled_category

ENTITY = "isc_apic_script"
PARAMETER_TYPES = {"string", "string2", "int", "long", "double", "decimal", "datetime", "boolean", "ENUM", "STRUCT", "unknown"}
SWITCHES = {"auth_required", "disable_trace", "not_publish", "omit_empty_params", "record_log"}
TEXT_LIMITS = {"description": 500, "in_digest": 100, "out_digest": 100, "namespace": 255,
               "wsinputparam": 150, "wsoutputparam": 150, "openapi_version": 1}
RESOURCE_TABLES = {"isc_data_source": "t_isc_datasource", "isc_data_copy": "t_iscb_data_copy",
                   "isc_custom_function": "t_isc_custom_function", "isc_apic_for_external_api": "t_iscb_external_api",
                   "isc_service_flow": "t_isc_service_flow", "isc_apic_mservice": "t_iscb_mservice_api",
                   "isc_apic_webapi": "t_iscb_apic_webapi"}


def add_custom_api_command(commands):
    menu = commands.add_parser("custom-api", help="配置、回读、测试和导出所选环境的自定义 API 登记")
    modes = menu.add_subparsers(dest="mode", required=True)
    for mode in ("create", "show", "enable", "disable", "test", "export", "document", "logs"):
        parser = modes.add_parser(mode)
        parser.add_argument("code", help="自定义 API 登记编码")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(handler=run_custom_api, verify_timeout=0)
    modes.choices["create"].add_argument("config", type=Path, help="登记配置 JSON")
    modes.choices["show"].add_argument("--platform", action="store_true", help="同时重新加载原生脚本编辑器并核对内容")
    tester = modes.choices["test"]
    tester.add_argument("--input", type=Path, required=True, help="原生测试请求的 JSON 文件")
    tester.add_argument("--password-env", help="集成测试密码变量，默认取所选环境的 ISCB_TEST_PASSWORD")
    expected = tester.add_mutually_exclusive_group(required=True)
    expected.add_argument("--expect-json", type=Path, help="响应必须包含的 JSON 字段和值")
    expected.add_argument("--expect-error", help="原生平台错误应包含的文本")
    modes.choices["export"].add_argument("--output", type=Path, help="指定 DTS 路径，省略时校验后丢弃")
    modes.choices["document"].add_argument("--output", type=Path, help="指定 PDF 路径，省略时校验后丢弃")
    modes.choices["logs"].add_argument("--limit", type=int, default=20, help="最多读取 1 至 100 条调用日志")


def parameter_rows(config, group, *, parameter_types=PARAMETER_TYPES, text_limit=None, description_required=False):
    rows = config.get(group, [])
    if not isinstance(rows, list):
        raise ValueError(f"{group} 需要提供参数数组")
    allowed = {"field", "type", "array", "description"}
    if group == "inputs":
        allowed |= {"required", "default"}
    parsed = []
    types = {}
    for index, row in enumerate(rows, 1):
        label = f"{group} 第 {index} 行"
        if not isinstance(row, dict) or row.keys() - allowed:
            raise ValueError(f"{label} 包含未知字段")
        name = row.get("field")
        kind = row.get("type")
        if not isinstance(name, str) or not name.strip() or len(name) > 255 or name != name.strip() or name in types:
            raise ValueError(f"{label} 的参数名为空、重复或超长")
        if not isinstance(kind, str) or kind not in parameter_types:
            raise ValueError(f"{label} 的数据类型未登记")
        if "." in name and types.get(name.rpartition(".")[0]) != "STRUCT":
            raise ValueError(f"{label} 需要先声明所属结构字段")
        values = {"field": name, "type": kind, "array": row.get("array", False), "description": row.get("description", "")}
        if group == "inputs":
            values.update(required=row.get("required", False), default=row.get("default", ""))
        for key, value in values.items():
            if key in {"array", "required"} and not isinstance(value, bool):
                raise ValueError(f"{label} 的 {key} 需要提供布尔值")
            if key in {"description", "default"} and (not isinstance(value, str) or text_limit is not None and len(value) > text_limit):
                raise ValueError(f"{label} 的 {key} 需要提供符合长度限制的字符串")
        if description_required and not values["description"].strip():
            raise ValueError(f"{label} 需要填写原生必填的字段描述")
        types[name] = kind
        parsed.append(values)
    return parsed


def create_config(path):
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    allowed = {"name", "script", "script_file", "inputs", "outputs", "category", "resources"} | SWITCHES | TEXT_LIMITS.keys()
    if not isinstance(config, dict) or config.keys() - allowed:
        raise ValueError("自定义 API 配置包含未知字段")
    name = config.get("name")
    if not isinstance(name, str) or not name.strip() or name.strip() != name:
        raise ValueError("请提供无首尾空格的登记名称")
    if ("script" in config) == ("script_file" in config):
        raise ValueError("请提供 script 或 script_file 中的一项")
    script = config.get("script")
    if "script_file" in config:
        if not isinstance(config["script_file"], str) or not config["script_file"]:
            raise ValueError("script_file 需要提供脚本路径")
        script = (path.parent / config["script_file"]).read_text(encoding="utf-8-sig")
    if not isinstance(script, str) or not script.strip() or len(script) > 2_000_000:
        raise ValueError("脚本不能为空或超过原生编辑器的长度限制")
    fields = {"name": name, "not_publish": True}
    for key in config.keys() & SWITCHES:
        if not isinstance(config[key], bool):
            raise ValueError(f"{key} 需要提供布尔值")
        fields[key] = config[key]
    for key in config.keys() & TEXT_LIMITS:
        if not isinstance(config[key], str) or len(config[key]) > TEXT_LIMITS[key]:
            raise ValueError(f"{key} 需要提供符合原生长度限制的字符串")
        fields[key] = config[key]
    if fields.get("openapi_version", "2") not in {"1", "2"}:
        raise ValueError("openapi_version 需要提供 1 或 2")
    category = config.get("category")
    if "category" in config and (not isinstance(category, str) or not category.strip()):
        raise ValueError("category 需要提供已启用的所选环境的自定义分类编码")
    entries = {group: parameter_rows(config, group) for group in ("inputs", "outputs")}
    return fields, script, entries, enabled_category(category) if category else None, resource_rows(config)


def resource_rows(config):
    from psycopg2 import sql

    resources = config.get("resources", [])
    if not isinstance(resources, list):
        raise ValueError("resources 需要提供依赖资源数组")
    checked = []
    for row in resources:
        if not isinstance(row, dict) or row.keys() != {"category", "code", "alias"}:
            raise ValueError("依赖资源需要 category、code 和 alias")
        category, code, alias = row["category"], row["code"], row["alias"]
        if not isinstance(category, str) or category not in RESOURCE_TABLES or not isinstance(code, str) or not code.strip():
            raise ValueError("依赖资源类型或编码无效")
        if not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,49}", alias):
            raise ValueError("依赖资源别名须为 1 至 50 位字母、数字和下划线，且不能以数字开头")
        checked.append((category, code, alias))
    if len({alias for _, _, alias in checked}) != len(checked):
        raise ValueError("依赖资源别名不可重复")
    if not checked:
        return []
    resolved = []
    with cursor(route_database("eip")) as query:
        for category, code, alias in checked:
            query.execute(sql.SQL("SELECT fid::text AS id FROM {} WHERE fnumber = %s LIMIT 2").format(
                sql.Identifier("public", RESOURCE_TABLES[category])), (code,))
            rows = query.fetchall()
            if len(rows) != 1:
                raise ValueError(f"平台依赖资源编码没有唯一匹配：{category}/{code}")
            resolved.append({"category": category, "id": rows[0]["id"], "alias": alias})
    return resolved


def read_custom_api(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT s.fid::text AS id, s.fnumber AS code, l.fname AS name, trim(s.fenable) AS enabled,
                   trim(s.fpub_status) AS publish_status, s.fgroupid::text AS group_id,
                   s.fscript_tag_tag AS script, coalesce(nullif(s.fdescription, ' '), '') AS description,
                   coalesce(nullif(s.fin_digest, ' '), '') AS in_digest, coalesce(nullif(s.fout_digest, ' '), '') AS out_digest,
                   coalesce(nullif(s.fnamespace, ' '), '') AS namespace,
                   coalesce(nullif(s.fwsinputparam, ' '), '') AS wsinputparam,
                   coalesce(nullif(s.fwsoutputparam, ' '), '') AS wsoutputparam,
                   trim(s.fopenapi_version) AS openapi_version,
                   s.fauth_required = '1' AS auth_required, s.fdisable_trace = '1' AS disable_trace,
                   s.fnot_publish = '1' AS not_publish, s.fomit_empty_params = '1' AS omit_empty_params,
                   s.frecord_log = '1' AS record_log
            FROM public.t_iscb_apic_script s LEFT JOIN public.t_iscb_apic_script_l l
                     ON l.fid = s.fid AND l.flocaleid = 'zh_CN'
            WHERE s.fnumber = %s LIMIT 2
        """, (code,))
        records = query.fetchall()
        if not records:
            return None
        if len(records) != 1:
            raise ValueError("平台自定义 API 编码没有唯一匹配")
        record = dict(records[0])
        script = (record.pop("script") or "").encode("utf-8")
        record["script_sha256"] = sha256(script).hexdigest()
        record["script_bytes"] = len(script)
        query.execute("""
            SELECT trim(finput_field) AS field, trim(finput_data_type) AS type, finput_is_array = '1' AS array,
                   coalesce(nullif(finput_description, ' '), '') AS description,
                   coalesce(nullif(fdefault_value, ' '), '') AS "default", frequired = '1' AS required
            FROM public.t_iscb_apic_script_input WHERE fid = %s ORDER BY fseq, fentryid
        """, (record["id"],))
        record["inputs"] = [dict(row) for row in query.fetchall()]
        query.execute("""
            SELECT trim(foutput_field) AS field, trim(foutput_data_type) AS type, foutput_is_array = '1' AS array,
                   coalesce(nullif(foutput_description, ' '), '') AS description
            FROM public.t_iscb_apic_script_output WHERE fid = %s ORDER BY fseq, fentryid
        """, (record["id"],))
        record["outputs"] = [dict(row) for row in query.fetchall()]
        query.execute("""
            SELECT trim(fcategory) AS category, fresouce::text AS id, trim(falias) AS alias
            FROM public.t_iscb_apic_script_res WHERE fid = %s ORDER BY fseq, fentryid
        """, (record["id"],))
        record["resources"] = [dict(row) for row in query.fetchall()]
    return record


def run_custom_api(args):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_/-]{0,99}", args.code):
        raise ValueError("自定义 API 编码须为 1 至 100 位字母、数字、下划线、斜杠或连字符")
    record = read_custom_api(args.code)
    if args.mode == "create":
        if record:
            raise ValueError("平台已有同编码自定义 API")
        fields, script, entries, category, resources = create_config(args.config)
        invoke("custom-api-create", args.timeout, context={"entity": ENTITY, "code": args.code, "fields": fields,
               "script": script, "entries": entries, "category": category, "resources": resources})
        record = read_custom_api(args.code)
        if not record:
            raise ValueError("平台未回读到已保存的自定义 API")
        expected = {**fields, **entries, "resources": resources, "group_id": category["id"] if category else "0",
                    "script_sha256": sha256(script.encode("utf-8")).hexdigest()}
        mismatch = [key for key, value in expected.items() if record.get(key) != value]
        if mismatch:
            raise ValueError("平台自定义 API 回读与配置不一致：" + "、".join(mismatch))
    elif not record:
        raise ValueError("平台未找到指定的自定义 API")
    info = {"entity": ENTITY, "id": record["id"], "code": record["code"]}
    if args.mode == "logs":
        rows = read_integration_api_logs(record["id"], args.limit)
        print(json.dumps({"step": "custom-api-execution-logs", "code": args.code, "logs": rows}, ensure_ascii=False))
        return 0
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, ENTITY, record["id"], record["code"])
    if args.mode == "document":
        output = args.output.absolute() if args.output else None
        if output and (output.suffix.lower() != ".pdf" or not output.parent.is_dir() or os.path.lexists(output)):
            raise ValueError("请指定存在的目录和未被占用的 PDF 文件名")
        invoke("custom-api-document", args.timeout, context=info, output=str(output) if output else None)
        return 0
    if args.mode == "test":
        request = json.loads(args.input.read_text(encoding="utf-8-sig"))
        password_key = environment.secret_env_name(getattr(args, "password_env", None), "ISCB_TEST_PASSWORD")
        password = os.environ.get(password_key)
        if args.expect_json and not password:
            raise ValueError(f"平台原生测试需要通过环境变量 {password_key} 提供集成测试密码")
        if args.expect_error is not None and not args.expect_error.strip():
            raise ValueError("--expect-error 需要提供要匹配的错误文本")
        expected = json.loads(args.expect_json.read_text(encoding="utf-8-sig")) if args.expect_json else None
        invoke("custom-api-test", args.timeout, context={**info, "testInput": request, "testPassword": password,
               "expectedError": args.expect_error, "expected": expected})
        return 0
    if args.mode == "show" and args.platform:
        invoke("custom-api-show", args.timeout, context={**info, "scriptSha256": record["script_sha256"]})
    if args.mode in {"enable", "disable"}:
        expected_enabled = "1" if args.mode == "enable" else "0"
        if record["enabled"] != expected_enabled:
            invoke("custom-api-status", args.timeout, context={**info, "action": args.mode})
            current = read_custom_api(args.code)
            if not current or current["id"] != record["id"] or current["enabled"] != expected_enabled:
                raise ValueError("平台自定义 API 没有回读到预期使用状态")
            record = current
    print(json.dumps({"step": "custom-api-readback", **record}, ensure_ascii=False))
    return 0
