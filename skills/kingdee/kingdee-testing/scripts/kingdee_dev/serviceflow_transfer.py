"""Import one native service flow and verify the DEV task and persisted design."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from database import cursor, route_database
from webapi_transfer import MAX_BYTES, wait_import_task, webapi_import_results

ENTITY = "isc_service_flow"
FLOW_CODE = re.compile(r"[A-Za-z0-9_.-]{1,60}")


def add_flow_transfer_commands(modes):
    importer = modes.add_parser("import-dts", help="导入一个 DEV 服务流程及其引用")
    importer.add_argument("code")
    importer.add_argument("file", type=Path)
    importer.add_argument("--replace", action="store_true", help="覆盖同编码同内码的 DEV 流程")
    importer.add_argument("--parse-only", action="store_true", help="仅上传、解析并核对目标资源")
    importer.add_argument("--timeout", type=int, default=65)
    importer.add_argument("--verify-timeout", type=int, default=90)
    importer.set_defaults(handler=import_service_flow)

    results = modes.add_parser("import-results", help="核对 DEV 服务流程 DTS 导入任务")
    results.add_argument("code")
    results.add_argument("--task")
    results.add_argument("--state", choices=("READY", "SUCCESS", "FAILED", "OMITTED"))
    results.add_argument("--limit", type=int, default=20)
    results.set_defaults(handler=service_flow_import_results, timeout=60, verify_timeout=0)


def json_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("DTS 包含重复 JSON 键")
        obj[key] = value
    return obj


def package_records(content):
    for line in content.decode("utf-8-sig").splitlines():
        value = line.strip()
        if not value:
            continue
        if not value.startswith("({") or not value.endswith("})"):
            raise ValueError("文件不是平台原生 DTS")
        row = json.loads(value[1:-1], object_pairs_hook=json_object)
        if not isinstance(row.get("$isref"), bool) or not all(
            isinstance(row.get(key), str) and row[key] for key in ("$entityname", "number")
        ):
            raise ValueError("DTS 包含未标明类型、编码或主引用关系的记录")
        yield row


def parse_package(content, code):
    if not FLOW_CODE.fullmatch(code):
        raise ValueError("请输入准确的服务流程编码")
    records = list(package_records(content))
    mains = [row for row in records if not row["$isref"]]
    if len(mains) != 1 or (mains[0]["$entityname"], mains[0]["number"]) != (ENTITY, code):
        raise ValueError("DTS 须包含唯一且指定编码的服务流程主资源")
    root = mains[0]
    identifier = str(root.get("id", ""))
    if not re.fullmatch(r"[1-9][0-9]{0,18}", identifier) or int(identifier) > 2**63 - 1:
        raise ValueError("DTS 未包含有效的服务流程内码")
    definition = decode_definition(root.get("define_json_tag"))
    if not isinstance(definition.get("nodes"), dict) or not isinstance(definition.get("links"), dict):
        raise ValueError("DTS 服务流程缺少有效的节点或连线图")
    refs = Counter((r["$entityname"], r["number"]) for r in records if r["$isref"])
    return int(identifier), root, definition, refs


def package_content_signature(content):
    """Compare each native resource while allowing the main flow to be published later."""
    records = Counter()
    for record in package_records(content):
        if not record["$isref"]:
            record.pop("version", None)
            record.pop("modifytime", None)
        records[json.dumps(record, sort_keys=True, ensure_ascii=True)] += 1
    return records


def decode_definition(raw):
    if not isinstance(raw, str):
        raise ValueError("DTS 流程图格式无效")
    text = raw.strip()
    graph = json.loads(text[1:-1] if text.startswith("(") and text.endswith(")") else text,
                       object_pairs_hook=json_object)
    if not isinstance(graph, dict):
        raise ValueError("DTS 流程图不是对象")
    return graph


def design_rows(code, identifier):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid, fnumber, fdefine_json_tag, fversion, fis_released, fenable, fstatus, fmodifytime
              FROM public.t_isc_service_flow
            WHERE fnumber=%s OR fid=%s LIMIT 3
        """, (code, identifier))
        return [dict(row) for row in query]


def reference_keys(rows):
    refs = Counter()
    for row in rows:
        kind = re.search(r"\(([A-Za-z0-9_]+)\)$", row["type"] or "")
        if not kind:
            raise ValueError("DEV DTS 引用缺少原生资源类型")
        refs[(kind[1], row["code"])] += 1
    return refs


def verify_task(task, code, action, refs, completed):
    state, progress = ("SUCCESS", "IMPORTED") if completed else ("READY", "PARSED")
    expected = {"code": code, "type": f"服务流程({ENTITY})", "operation": action, "state": state}
    allowed = {"SUCCESS", "OMITTED"} if completed else {"READY"}
    if (task["state"] != state or task["progress"] != progress or task["resources"] != [expected]
            or reference_keys(task["references"]) != refs
            or any(r["operation"] != "INSERT" or r["state"] not in allowed for r in task["references"])):
        raise ValueError(f"DEV 导入任务 {task['task']} 的主资源、引用范围或状态与预期不符")


def verify_preview_identity(task, code, identifier, target_exists):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fres_pk::text AS id, (flocal_time IS NOT NULL) AS target_exists
            FROM public.t_iscb_dts_imp_mrs2 WHERE fid=%s AND fnumber=%s LIMIT 2
        """, (task["id"], code))
        rows = [dict(row) for row in query]
    if rows != [{"id": str(identifier), "target_exists": target_exists}]:
        raise ValueError(f"DEV 导入任务 {task['task']} 的主资源内码或已有目标与预检不符")


def read_dts(path):
    if path.suffix.lower() != ".dts" or not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("请传入不超过 50 MB 的原生 DTS 文件")
    with path.open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("DTS 文件超过 50 MB")
    return content


def import_service_flow(args):
    if not 1 <= args.verify_timeout <= 600:
        raise ValueError("导入等待须在 1 至 600 秒之间")
    content = read_dts(args.file)
    identifier, root, definition, refs = parse_package(content, args.code)
    before = design_rows(args.code, identifier)
    if before and (len(before) != 1 or (before[0]["fnumber"], before[0]["fid"]) != (args.code, identifier)):
        raise ValueError("DTS 流程编码、内码与 DEV 记录冲突")
    if before and not (args.replace or args.parse_only):
        raise ValueError("DEV 已有同编码服务流程，覆盖时请指定 --replace")
    digest = hashlib.sha256(content).hexdigest()
    action = "UPDATE" if before else "INSERT"
    from dts_transport import DtsTransport
    with DtsTransport(args.timeout) as transport:
        page, listed = transport.open_list()
        if before:
            transport.require_visible(page, listed, args.code, identifier)
        wizard, number = transport.open_import(page)
        print(json.dumps({"step": "service-flow-import-task-opened", "task": number, "code": args.code}, ensure_ascii=False), flush=True)
        transport.upload(wizard, args.file.name, content)
        executor = transport.start_job(wizard, "bar_save", "save", "contentChange", "请确认需要导入的文件已全部上传")
        print(json.dumps({"step": "service-flow-import-parse-started", "task": number}), flush=True)
        transport.act(executor, "", "loadData")
        parsed = wait_import_task(number, args.verify_timeout, parsed=True, entity=ENTITY)
        # The native parser records UPDATE for main resources even on first import.
        verify_task(parsed, args.code, "UPDATE", refs, completed=False)
        verify_preview_identity(parsed, args.code, identifier, bool(before))
        print(json.dumps({"step": "service-flow-import-preview", "task": number, "code": args.code,
                          "action": action, "references": sum(refs.values()), "sha256": digest}, ensure_ascii=False))
        if args.parse_only:
            return 0
        if design_rows(args.code, identifier) != before:
            raise ValueError(f"DEV 目标在解析后发生变化，本次未提交导入（任务 {number}）")
        wizard = transport.reopen_parsed(parsed, args.code)
        executor = transport.start_job(wizard, "btn_import", "import", "import", "主资源仅支持覆盖")
        print(json.dumps({"step": "service-flow-import-apply-started", "task": number}), flush=True)
        transport.act(executor, "", "loadData")
        completed = wait_import_task(number, args.verify_timeout, parsed=False, entity=ENTITY)
        verify_task(completed, args.code, "UPDATE", refs, completed=True)
        after = design_rows(args.code, identifier)
        if (len(after) != 1 or (after[0]["fnumber"], after[0]["fid"]) != (args.code, identifier)
                or decode_definition(after[0]["fdefine_json_tag"]) != definition):
            raise ValueError(f"DEV 设计态流程图与包不一致，请先核查已完成任务 {number}")
        from serviceflows import flow_copy_snapshot
        _, variables, resources, _ = flow_copy_snapshot(identifier)
        if ([v["fname"] for v in variables] != [r["var_name"] for r in root.get("variables", [])]
                or [r["falias"] for r in resources] != [r["res_alias"] for r in root.get("resources", [])]):
            raise ValueError(f"DEV 流程变量或资源别名与包不一致，请核查已完成任务 {number}")
        counts = Counter(x["state"] for x in completed["references"])
        print(json.dumps({"step": "service-flow-import-verified", "task": number, "code": args.code,
                          "nodes": len(definition["nodes"]), "links": len(definition["links"]),
                          "references": dict(counts), "sha256": digest}, ensure_ascii=False))
        return 0


def export_service_flow(args, flow):
    from dts_transport import DtsTransport
    output = args.output.absolute() if args.output else None
    if output and (output.suffix.lower() != ".dts" or os.path.lexists(output) or not output.parent.is_dir()):
        raise ValueError("导出路径须为现有目录下尚不存在的 DTS 文件")
    before = design_rows(args.code, flow["fid"])
    if len(before) != 1 or before[0]["fnumber"] != args.code or before[0]["fid"] != flow["fid"]:
        raise ValueError("数据库中未找到唯一的指定服务流程")
    expected = None
    if args.expect_dts:
        expected = read_dts(args.expect_dts)
        if parse_package(expected, args.code)[0] != flow["fid"]:
            raise ValueError("校验用 DTS 与目标服务流程内码不匹配")
    with DtsTransport(args.timeout) as transport:
        page, listed = transport.open_list()
        selected = transport.select(page, listed, args.code, flow["fid"])
        result = transport.act(page, "toolbarap", "itemClick", ["export_flow", "export_flow"], selected)
        content = transport.download(result, MAX_BYTES)
    identifier, _, definition, _ = parse_package(content, args.code)
    if identifier != flow["fid"] or design_rows(args.code, identifier) != before:
        raise ValueError("原生 DTS 内码与目标不符，或导出期间数据库设计态发生变化")
    database_match = definition == decode_definition(before[0]["fdefine_json_tag"])
    if expected is not None and package_content_signature(content) != package_content_signature(expected):
        raise ValueError("当前平台 DTS 与指定的校验包不一致，未保留文件")
    if not database_match and expected is None:
        raise ValueError("原生 DTS 与所选环境数据库设计态不一致，可用 --expect-dts 指定已核实的同环境原包独立校验")
    if output:
        with TemporaryDirectory(prefix="kingdee-dts-", dir=output.parent) as directory:
            stage = Path(directory) / "export.dts"
            stage.write_bytes(content)
            stage.chmod(0o600)
            os.link(stage, output)
    print(json.dumps({"step": "download-verified", "bytes": len(content), "retained": bool(output),
                      "sha256": hashlib.sha256(content).hexdigest(), "database_design_match": database_match,
                      "expected_dts_match": True if expected is not None else None}))
    return 0


def service_flow_import_results(args):
    if not FLOW_CODE.fullmatch(args.code):
        raise ValueError("请输入准确的服务流程编码")
    return webapi_import_results(args, entity=ENTITY, prefix="service-flow")
