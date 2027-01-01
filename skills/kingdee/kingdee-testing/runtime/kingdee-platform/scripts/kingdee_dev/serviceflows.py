"""Service-flow operations with readback by flow, release and instance."""
import json
from pathlib import Path
import re
from time import monotonic, sleep

import environment
from database import cursor, route_database
from resources import service_flow
from runner import invoke
from serviceflow_resources import RESOURCE_EDITS, add_flow_resource_commands, edit_flow_resources, list_flow_resources
from webapi_category import enabled_category
from serviceflow_transfer import add_flow_transfer_commands


FLOW_CODE = re.compile(r"[A-Za-z0-9_.-]{1,60}")
FLOW_NAME_LIMIT = 50
FLOW_PRIORITIES = {"-9000", "-7000", "-5000", "-3000", "+0000", "+3000", "+5000", "+7000", "+9000"}


def add_service_flow_command(commands):
    legacy_show = commands.add_parser("service-flow-check", help="只读核对服务流程详情，兼容 service-flow show")
    legacy_show.add_argument("code")
    legacy_show.add_argument("--timeout", type=int, default=30)
    legacy_show.set_defaults(command="service-flow", mode="show", verify_timeout=0, handler=run_service_flow)
    command = commands.add_parser("service-flow", help="管理服务流程和运行实例")
    modes = command.add_subparsers(dest="mode", required=True)
    for mode in ("create", "show", "link-start-end", "release", "run", "wait", "instances", "export", "enable", "disable"):
        subcommand = modes.add_parser(mode)
        subcommand.add_argument("code")
        subcommand.add_argument("--timeout", type=int, default=60)
        subcommand.set_defaults(verify_timeout=0, handler=run_service_flow)
        if mode == "show":
            for reader in (subcommand, legacy_show):
                source = reader.add_mutually_exclusive_group()
                source.add_argument("--isolated-browser", action="store_true",
                                    help="使用临时无头 Chromium 只读核对所选环境的详情，不接管其他设备")
                source.add_argument("--db-only", action="store_true",
                                    help="只读流程状态、当前版本发布记录和资源别名，不打开浏览器或导出 DTS")
        if mode == "create":
            subcommand.add_argument("--name", required=True)
            subcommand.add_argument("--parameters", type=Path, help="包含有序简单值变量的 JSON 数组")
        if mode in {"run", "wait"}:
            subcommand.add_argument("--verify-timeout", type=int, default=360)
            subcommand.add_argument("--expect-values", type=Path, help="断言流程实例变量快照的 JSON 对象")
        if mode == "run":
            subcommand.add_argument("--input", type=Path, help="按变量名传入 JSON 标量或数组")
            subcommand.add_argument("--expressions", type=Path, help="按变量名传入原生参数表达式")
        if mode == "instances":
            subcommand.add_argument("--db-only", action="store_true", help="只读已发布版本及实例，无需浏览器")
        if mode == "wait":
            subcommand.add_argument("--expect-event", action="store_true", help="核对实例所属发布版本为事件启动")
            subcommand.add_argument("--instance", required=True, help="本次运行结果中返回的实例内码")
        if mode == "export":
            subcommand.add_argument("--output", type=Path)
            subcommand.add_argument("--expect-dts", type=Path, help="用已核实的同环境原包核对流程及引用")
    copy = modes.add_parser("copy", help="从已有服务流程生成独立、未发布的草稿")
    copy.add_argument("code", help="源服务流程编码")
    copy.add_argument("--target", required=True, help="副本的新编码")
    copy.add_argument("--name", help="副本名称，省略时沿用源流程名称")
    copy.add_argument("--timeout", type=int, default=105)
    copy.set_defaults(verify_timeout=0, handler=run_service_flow)
    update = modes.add_parser("update", help="修改服务流程属性并重新读取保存结果")
    update.add_argument("code", help="服务流程编码")
    update.add_argument("--properties", required=True, type=Path,
                        help="JSON 对象，支持 name、comment、proc_digest、priority、auto_save_time、classification")
    update.add_argument("--timeout", type=int, default=95)
    update.set_defaults(verify_timeout=0, handler=run_service_flow)
    add_flow_resource_commands(modes, run_service_flow)
    add_flow_transfer_commands(modes)


def flow_copy_snapshot(flow_id):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT l.fname AS name,p.finit_mode,p.fclassification,p.fcomment,p.fproc_digest,p.floglevel,
                   p.fpriority,p.fdisable_trace,p.fauto_save_time,p.flog_record_count,p.fjob_mutex,p.fmq_subscriber
              FROM public.t_isc_service_flow p
              LEFT JOIN public.t_isc_service_flow_l l ON l.fid=p.fid AND l.flocaleid='zh_CN'
             WHERE p.fid=%s
        """, (flow_id,))
        properties = dict(query.fetchone())
        query.execute("""
            SELECT fname,fdesc,fcategory,ftype,fis_input_param,fis_output_param,fis_array,fdefault_value,fsource
              FROM public.t_isc_service_flow_var WHERE fid=%s ORDER BY fseq,fentryid
        """, (flow_id,))
        variables = [dict(row) for row in query.fetchall()]
        query.execute("""
            SELECT fcategory,fresouce,falias,fsource,fres_source_text
              FROM public.t_isc_service_flow_res WHERE fid=%s ORDER BY fseq,fentryid
        """, (flow_id,))
        resources = [dict(row) for row in query.fetchall()]
    graph = flow_definition(flow_id)
    return properties, variables, resources, {key: graph.get(key, {}) for key in ("nodes", "links")}


def copy_flow(args, source):
    if not FLOW_CODE.fullmatch(args.target) or args.target == args.code:
        raise ValueError("副本须使用不同且有效的服务流程编码")
    require_unused_flow_code(args.target)
    properties, parameters, resources, topology = flow_copy_snapshot(source["fid"])
    name = args.name if args.name is not None else properties["name"]
    if not isinstance(name, str) or not name.strip() or len(name) > FLOW_NAME_LIMIT:
        raise ValueError("请输入有效的服务流程副本名称")
    invoke("service-flow-copy", args.timeout, context={"code": args.code, "id": str(source["fid"]),
           "targetCode": args.target, "targetName": name})
    derived = service_flow(args.target)
    derived_properties, derived_variables, derived_resources, derived_topology = flow_copy_snapshot(derived["fid"])
    if (derived["fid"] == source["fid"] or derived["fversion"] != 0 or derived["fenable"] != "0" or
            derived["fis_released"] != "0" or release_ids(derived["fid"])):
        raise ValueError("平台副本没有保存为独立、停用、未发布的草稿")
    if derived_properties != {**properties, "name": name}:
        raise ValueError("平台副本的流程属性与预期不一致")
    if (derived_variables, derived_resources, derived_topology) != (parameters, resources, topology):
        raise ValueError("平台副本的变量、资源或流程图与源流程不一致")
    if flow_copy_snapshot(source["fid"]) != (properties, parameters, resources, topology):
        raise ValueError("平台源流程在复制期间发生变更")
    emit_flow({"step": "service-flow-copy-verified", "source": args.code, "code": args.target,
               "id": str(derived["fid"]), "variables": len(parameters), "resources": len(resources),
               "nodes": len(topology["nodes"]), "links": len(topology["links"])})
    return 0


def update_flow(args, flow):
    values = flow_json_object(args.properties, "流程属性")
    names = {"name": "name", "comment": "fcomment", "proc_digest": "fproc_digest",
             "priority": "fpriority", "auto_save_time": "fauto_save_time", "classification": "fclassification"}
    if not values or values.keys() - names.keys():
        raise ValueError("流程属性为空或含有未支持的字段")
    for key, limit in {"name": FLOW_NAME_LIMIT, "comment": 1000, "proc_digest": 250}.items():
        if key in values and (not isinstance(values[key], str) or len(values[key]) > limit):
            raise ValueError(f"{key} 必须为最多 {limit} 个字符的字符串")
    if "name" in values and not values["name"].strip():
        raise ValueError("请输入服务流程名称")
    if "priority" in values and (not isinstance(values["priority"], str) or values["priority"] not in FLOW_PRIORITIES):
        raise ValueError("请选择平台支持的流程优先级")
    if "auto_save_time" in values and (type(values["auto_save_time"]) is not int
                                       or not 0 <= values["auto_save_time"] <= 2147483647):
        raise ValueError("自动保存时间须为非负整数")
    expected = {names[key]: value for key, value in values.items()}
    if "classification" in values:
        if not isinstance(values["classification"], str) or not values["classification"].strip():
            raise ValueError("请输入有效的所选环境的分类编码")
        category = enabled_category(values.pop("classification"))
        values["classification"] = category["id"]
        expected["fclassification"] = int(category["id"])
    properties, variables, resources, topology = flow_copy_snapshot(flow["fid"])
    invoke("service-flow-update", args.timeout,
           context={"id": str(flow["fid"]), "code": args.code, "properties": values})
    current = service_flow(args.code)
    persisted = flow_copy_snapshot(current["fid"])
    if current != flow or persisted != ({**properties, **expected}, variables, resources, topology):
        differences = [key for key, value in expected.items() if persisted[0].get(key) != value]
        raise ValueError("平台流程属性回读不一致：" + (", ".join(differences) or "流程状态或其他属性"))
    emit_flow({"step": "service-flow-update-verified", "code": args.code, "properties": sorted(values)})
    return 0


def flow_definition(flow_id):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fdefine_json_tag FROM public.t_isc_service_flow WHERE fid = %s", (flow_id,))
        raw = query.fetchone()["fdefine_json_tag"].strip()
    return json.loads(raw[1:-1] if raw.startswith("(") and raw.endswith(")") else raw) if raw else {}


def release_ids(flow_id, version=None):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid FROM public.t_isc_service_flow_r WHERE fflow_id = %s AND (%s IS NULL OR fversion = %s)
            ORDER BY fversion DESC, fid DESC LIMIT 30
        """, (flow_id, version, version))
        return [row["fid"] for row in query.fetchall()]


INSTANCE_SELECT = """
    SELECT i.fid::text AS id, i.fnumber AS number, i.fstate AS state, i.freleased_flow::text AS release_id,
           i.fexec_time AS execution_ms, i.fcreated_time::text AS created_at, i.fmodified_time::text AS modified_at,
           r.fversion AS version, r.finit_mode AS init_mode
    FROM public.t_isc_sf_proc_inst i
    JOIN public.t_isc_service_flow_r r ON r.fid = i.freleased_flow
    WHERE i.freleased_flow = ANY(%s)
"""


def flow_instances(ids, maximum=10):
    if not ids:
        return []
    with cursor(route_database("eip")) as query:
        query.execute(INSTANCE_SELECT + " ORDER BY i.fid DESC LIMIT %s", (ids, maximum))
        return [dict(row) for row in query.fetchall()]


def flow_instance(ids, instance_id):
    with cursor(route_database("eip")) as query:
        query.execute(INSTANCE_SELECT + " AND i.fid = %s", (ids, instance_id))
        row = query.fetchone()
    if not row:
        raise ValueError("实例内码不属于指定服务流程")
    return dict(row)


def decode_flow_json(raw):
    text = (raw or "").strip()
    return json.loads(text[1:-1] if text.startswith("(") and text.endswith(")") else text)


def released_flow_variables(release_id):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fdefine_json_tag FROM public.t_isc_service_flow_r WHERE fid=%s", (release_id,))
        row = query.fetchone()
    if not row or not row["fdefine_json_tag"]:
        raise ValueError("未找到指定的发布定义")
    variables = decode_flow_json(row["fdefine_json_tag"]).get("variables", [])
    if not isinstance(variables, list):
        raise ValueError("发布定义的变量结构不受支持")
    return variables


def flow_json_object(path, label):
    if path is None:
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} 需要提供以变量名为键的 JSON 对象")
    return value


def build_flow_inputs(variables, supplied, expressions):
    inputs = {item["name"]: item for item in variables if item.get("is_input") is True}
    unknown = (supplied.keys() | expressions.keys()) - inputs.keys()
    if unknown:
        raise ValueError("发布定义中没有指定的入参：" + "、".join(sorted(unknown)))
    if supplied.keys() & expressions.keys():
        raise ValueError("同一个入参只能使用值或表达式")
    result = []
    for name, declaration in inputs.items():
        row = {"name": name, "type": declaration["type"].lower(), "array": declaration.get("is_array") is True}
        if name in expressions:
            expression = expressions[name]
            if not isinstance(expression, str) or not expression.strip() or len(expression) > 2000:
                raise ValueError(f"{name} 需要提供 1 至 2000 字符的原生表达式")
            row.update(field="express_value", value=expression)
        elif name in supplied:
            value = supplied[name]
            if row["array"] != isinstance(value, list):
                raise ValueError(f"{name} 的多值属性与输入不匹配")
            if isinstance(value, (list, dict)) or value is None:
                row.update(field="express_value", value=json.dumps(value, ensure_ascii=False, allow_nan=False))
            elif isinstance(value, str):
                row.update(field="value", value=value)
            else:
                row.update(field="value", value=json.dumps(value, allow_nan=False))
            if len(row["value"]) > (255 if row["field"] == "value" else 2000):
                raise ValueError(f"{name} 超出原生输入长度限制")
        result.append(row)
    return result


def verify_flow_instance_values(instance, expected):
    variables = released_flow_variables(instance["release_id"])
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fcontext_tag FROM public.t_isc_sf_proc_inst WHERE fid=%s AND freleased_flow=%s",
                      (instance["id"], instance["release_id"]))
        row = query.fetchone()
    snapshot = decode_flow_json(row["fcontext_tag"]) if row and row["fcontext_tag"] else {}
    memory = snapshot.get("memory", {})
    values = memory.get("values")
    if str(memory.get("flow")) != instance["release_id"] or not isinstance(values, list) or len(values) < len(variables):
        raise ValueError("实例变量快照与发布定义不一致")
    actual = {item["name"]: values[index] for index, item in enumerate(variables)}
    mismatch = [name for name, value in expected.items() if name not in actual or
                json.dumps(actual[name], sort_keys=True) != json.dumps(value, sort_keys=True)]
    if mismatch:
        raise ValueError("实例变量与预期不一致：" + "、".join(mismatch))
    emit_flow({"step": "service-flow-output-verified", "instance": instance["id"], "variables": list(expected)})


def emit_flow(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def flow_create_parameters(path):
    if path is None:
        return []
    provided = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(provided, list) or not provided or len(provided) > 100:
        raise ValueError("--parameters 需要包含 1 至 100 条流程变量的 JSON 数组")
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fnumber,fid::text AS id FROM public.t_isc_type_simple_value")
        simple_types = {row["fnumber"]: row["id"] for row in query.fetchall()}
    parameters = []
    names = set()
    for row in provided:
        if not isinstance(row, dict) or row.keys() - {"name", "type", "description", "default", "input", "output", "array"}:
            raise ValueError("流程变量包含未知字段")
        name = row.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", name) or name in names:
            raise ValueError("流程变量名须是 1 至 100 个字母、数字或下划线组成的唯一标识，以字母或下划线开头")
        names.add(name)
        kind = row.get("type")
        if not isinstance(kind, str) or kind not in simple_types:
            raise ValueError("请选择当前环境已登记的简单值类型")
        text = {key: row.get(key, "") for key in ("description", "default")}
        if any(not isinstance(value, str) for value in text.values()):
            raise ValueError("流程变量的说明和默认值需要提供字符串")
        flags = {key: row.get(key, False) for key in ("input", "output", "array")}
        if any(not isinstance(value, bool) for value in flags.values()):
            raise ValueError("流程变量的输入、输出和多值属性需要提供布尔值")
        parameters.append({"name": name, "typeId": simple_types[kind], "typeCode": kind, **text, **flags})
    return parameters


def verify_flow_parameters(flow_id, expected):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fname AS name,ftype::text AS "typeId",fcategory,
                   coalesce(nullif(fdesc,' '),'') AS description,coalesce(nullif(fdefault_value,' '),'') AS "default",
                   fis_input_param='1' AS input,fis_output_param='1' AS output,fis_array='1' AS array
              FROM public.t_isc_service_flow_var WHERE fid=%s ORDER BY fseq,fentryid
        """, (flow_id,))
        actual = [dict(row) for row in query.fetchall()]
    expected = [{**{key: value for key, value in row.items() if key != "typeCode"},
                 "fcategory": "isc_type_simple_value"} for row in expected]
    if actual != expected:
        raise ValueError("平台服务流程变量回读与提交值或顺序不一致")


def require_unused_flow_code(code):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT 1 FROM public.t_isc_service_flow WHERE fnumber = %s LIMIT 1", (code,))
        if query.fetchone():
            raise ValueError("平台服务流程编码已存在")


def run_service_flow(args):
    isolated = getattr(args, "isolated_browser", False)
    if isolated and (args.mode != "show" or args.env != environment.selected):
        raise ValueError("隔离浏览器仅支持所选环境的服务流程详情核对")
    if not FLOW_CODE.fullmatch(args.code):
        raise ValueError("请输入服务流程的准确编码")
    name = getattr(args, "name", None)
    if args.mode == "create":
        if not name.strip() or len(name) > FLOW_NAME_LIMIT:
            raise ValueError(f"服务流程名称须为 1 至 {FLOW_NAME_LIMIT} 个字符")
        parameters = flow_create_parameters(getattr(args, "parameters", None))
        require_unused_flow_code(args.code)
        invoke("service-flow-create", args.timeout, context={"code": args.code, "name": name, "parameters": parameters})
    flow = service_flow(args.code)
    if args.mode == "show" and getattr(args, "db_only", False):
        version = flow["fversion"]
        if version is None:
            raise ValueError("服务流程缺少当前版本，无法核对发布记录")
        ids = release_ids(flow["fid"], version)
        match = "missing" if not ids else "unique" if len(ids) == 1 else "ambiguous"
        flags = {"0": False, "1": True}
        emit_flow({"step": "service-flow-state-readback", "code": args.code, "id": str(flow["fid"]),
                   "version": version, "released": flags.get(flow["fis_released"]), "enabled": flags.get(flow["fenable"]),
                   "releaseMatch": match, "releaseId": str(ids[0]) if len(ids) == 1 else None,
                   "resources": flow["resources"]})
        return 0
    if args.mode == "copy":
        return copy_flow(args, flow)
    if args.mode == "update":
        return update_flow(args, flow)
    if args.mode == "resources":
        return list_flow_resources(args, flow, flow_copy_snapshot)
    if args.mode in RESOURCE_EDITS:
        return edit_flow_resources(args, flow, flow_copy_snapshot)
    if args.mode == "create" and parameters:
        verify_flow_parameters(flow["fid"], parameters)
        emit_flow({"step": "service-flow-parameters-verified", "code": args.code, "parameters": len(parameters)})
    native = {"code": args.code, "id": str(flow["fid"]), "operation": args.mode}
    if args.mode in {"create", "show"}:
        options = {"isolatedBrowser": True} if isolated else {}
        evidence = invoke("service-flow-check", args.timeout, context=native, **options)
        if isolated and not any(event.get("step") == "service-flow-loaded" and event.get("code") == args.code
                                and event.get("numberMatch") is True and type(event.get("items")) is int
                                and event["items"] > 0 for event in evidence):
            raise ValueError("隔离浏览器未确认服务流程详情及编码")
    if args.mode == "link-start-end":
        if (flow["finit_mode"] != "MANUAL" or flow["fversion"] != 0 or flow_definition(flow["fid"])
                or flow["resources"]):
            raise ValueError("连接开始和结束仅适用于无资源、尚未绘图的新建手动流程")
        invoke("service-flow-link", args.timeout, context=native)
        graph = flow_definition(flow["fid"])
        links = list(graph.get("links", {}).values())
        if (len(links) != 1 or links[0]["type"] != "NormalTransition" or
                service_flow(args.code)["parameters"] != flow["parameters"]):
            raise ValueError("平台流程图没有保存预期的开始到结束连线")
        emit_flow({"step": "service-flow-graph-verified", "code": args.code, "links": len(links)})
    if args.mode in {"release", "run", "instances", "enable", "disable"}:
        return operate_flow(args, flow, native)
    if args.mode == "export":
        from serviceflow_transfer import export_service_flow
        return export_service_flow(args, flow)
    if args.mode == "wait":
        if not args.instance.isdecimal():
            raise ValueError("请输入服务流程实例内码")
        ids = release_ids(flow["fid"])
        return wait_for_instance(ids, set(), args.verify_timeout, args.instance,
                                 expected=flow_json_object(args.expect_values, "预期变量"), expect_event=args.expect_event)
    emit_flow({"step": "service-flow-readback", **flow})
    return 0


def operate_flow(args, flow, native):
    if args.mode == "run":
        if flow["finit_mode"] != "MANUAL" or flow["fis_released"] != "1" or flow["fenable"] != "1":
            raise ValueError("当前 CLI 支持已发布且启用的人工启动服务流程")
        ids = release_ids(flow["fid"], flow["fversion"])
        if len(ids) != 1:
            raise ValueError("当前版本的发布定义没有唯一匹配")
        variables = released_flow_variables(ids[0])
        native["parameters"] = build_flow_inputs(variables, flow_json_object(args.input, "值文件"),
                                                  flow_json_object(args.expressions, "表达式文件"))
        expected = flow_json_object(args.expect_values, "预期变量")
        if expected.keys() - {variable["name"] for variable in variables}:
            raise ValueError("发布定义中没有指定的预期变量")
        before = {row["id"] for row in flow_instances(ids)}
        invoke("service-flow-operation", args.timeout, context=native)
        return wait_for_instance(ids, before, args.verify_timeout, expected=expected)
    if args.mode == "instances":
        if not args.db_only:
            invoke("service-flow-operation", args.timeout, context=native)
        emit_flow({"step": "service-flow-instances", "code": args.code, "rows": flow_instances(release_ids(flow["fid"]))})
        return 0
    expected_state = {"enable": "1", "disable": "0"}.get(args.mode)
    if expected_state is None or flow["fenable"] != expected_state:
        invoke("service-flow-operation", args.timeout, context=native)
    current = service_flow(args.code)
    verified = (current["fenable"] == expected_state and current["fversion"] == flow["fversion"]
                and current["fis_released"] == flow["fis_released"] if expected_state is not None else
                current["fis_released"] == "1" and current["fversion"] > flow["fversion"]
                and bool(release_ids(current["fid"], current["fversion"])))
    emit_flow({"step": "service-flow-state-verified", "code": args.code, "passed": verified,
               "version": current["fversion"], "enabled": current["fenable"] == "1"})
    return 0 if verified else 1


def wait_for_instance(ids, before, timeout, instance_id=None, *, expected=None, expect_event=False):
    deadline = monotonic() + timeout
    while True:
        rows = [flow_instance(ids, instance_id)] if instance_id else [
            row for row in flow_instances(ids) if row["id"] not in before
        ]
        if expect_event and rows and rows[0]["init_mode"] != "EVENT":
            raise ValueError("指定实例的发布版本不是事件启动，不能计入事件验证")
        if len(rows) > 1:
            raise ValueError("出现多个新流程实例，请按 TraceId 识别本次运行")
        if (rows and rows[0]["state"] in {"Complete", "Failed", "Interrupted"}) or monotonic() >= deadline:
            result = rows[0] if rows else None
            emit_flow({"step": "service-flow-run-result", "instance": result})
            if expected and result and result["state"] == "Complete":
                verify_flow_instance_values(result, expected)
            return 0 if result and result["state"] == "Complete" else 1
        sleep(2)
