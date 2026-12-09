"""Use native WebAPI registration packages and verify the DEV import task."""
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from zipfile import BadZipFile, ZipFile

from database import route_database, cursor
from runner import export_integration_resource, invoke

ENTITY = "isc_apic_webapi"
IMPORT_TABLES = {ENTITY: "t_iscb_apic_webapi", "isc_apic_mservice": "t_iscb_mservice_api",
                 "isc_apic_for_external_api": "t_iscb_external_api", "isc_apic_by_sf": "t_iscb_apic_by_sf",
                 "isc_data_copy": "t_iscb_data_copy"}
MAX_BYTES = 50 * 1024 * 1024
RESULT_STATES = ("READY", "SUCCESS", "FAILED", "OMITTED")


def add_webapi_transfer_options(modes):
    modes.choices["export-zip"].add_argument("--output", type=Path, help="指定 .zip 保存路径，省略时校验后丢弃")
    add_dts_import_options(modes)


def add_dts_import_options(modes):
    importer = modes.choices["import-dts"]
    importer.add_argument("file", type=Path, help="平台原生 .dts 文件")
    importer.add_argument("--replace", action="store_true", help="覆盖编码及内码相同的目标资源")
    importer.add_argument("--parse-only", action="store_true", help="仅上传并解析，返回导入任务及资源清单")
    importer.add_argument("--verify-timeout", type=int, default=90, help="每个 DEV 后台任务的终态等待秒数")
    results = modes.choices["import-results"]
    results.add_argument("--task", help="原生导入任务单号")
    results.add_argument("--state", choices=RESULT_STATES, help="筛选主资源导入状态")
    results.add_argument("--limit", type=int, default=20)


def parse_webapi_dts(content, code, *, entity=ENTITY):
    records = []
    for line in content.decode("utf-8-sig").splitlines():
        text = line.strip()
        if not text:
            continue
        if not text.startswith("({") or not text.endswith("})"):
            raise ValueError("文件不是 DEV 原生 DTS 格式")
        record = json.loads(text[1:-1])
        if not isinstance(record, dict) or not record.get("$entityname"):
            raise ValueError("DTS 资源缺少类型")
        if "$isref" in record and not isinstance(record["$isref"], bool):
            raise ValueError("DTS 引用标记必须为布尔值")
        records.append(record)
    resources = [record for record in records if not record.get("$isref")]
    if len(resources) != 1 or resources[0]["$entityname"] != entity or resources[0].get("number") != code:
        raise ValueError("DTS 须包含唯一指定类型和编码的主资源")
    return resources[0]


def export_registered_api_zip(args, record, *, entity=ENTITY, prefix="webapi"):
    output = args.output.absolute() if args.output else None
    if output and (output.suffix.lower() != ".zip" or not output.parent.is_dir() or os.path.lexists(output)):
        raise ValueError("请指定存在的目录和未被占用的 ZIP 文件名")
    with TemporaryDirectory(prefix="kingdee-webapi-zip-", dir=output.parent if output else None) as directory:
        archive = Path(directory) / "registration.zip"
        invoke(prefix + "-export-zip", args.timeout, context={"entity": entity, "code": record["code"], "id": record["id"]},
               output=str(archive), discardAfterVerify=True)
        try:
            with ZipFile(archive) as bundle:
                members = [info for info in bundle.infolist() if not info.is_dir()]
                if len(members) != 1 or not members[0].filename.lower().endswith(".dts") or members[0].file_size > MAX_BYTES:
                    raise ValueError("DEV ZIP 未返回指定登记的单份 DTS")
                parse_webapi_dts(bundle.read(members[0]), record["code"], entity=entity)
        except BadZipFile as error:
            raise ValueError("DEV ZIP 文件无法读取") from error
        if output:
            os.link(archive, output)
    print(json.dumps({"step": prefix + "-zip-verified", "code": record["code"], "retained": bool(output)}, ensure_ascii=False))
    return 0


def import_task(task_code, entity=ENTITY):
    suffix = f"({entity})"
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, fbillno AS task, trim(fstate) AS state, trim(fprogress) AS progress
            FROM public.t_iscb_dts_imp_header WHERE fbillno = %s AND right(fres_type, %s) = %s LIMIT 2
        """, (task_code, len(suffix), suffix))
        rows = [dict(row) for row in query]
        if len(rows) > 1:
            raise ValueError("DEV 导入任务单号没有唯一匹配")
        if not rows:
            return None
        task = rows[0]
        for field, table in (("resources", "t_iscb_dts_imp_mrs2"), ("references", "t_iscb_dts_imp_rrs2")):
            query.execute(f"""
                SELECT fnumber AS code, ftype AS type, trim(foperation) AS operation, trim(fstate) AS state
                FROM public.{table} WHERE fid = %s ORDER BY fseq
            """, (task["id"],))
            task[field] = [dict(row) for row in query]
    return task


def wait_import_task(task_code, timeout, parsed, entity=ENTITY):
    deadline = monotonic() + timeout
    while True:
        task = import_task(task_code, entity)
        if task and (task["state"] == "FAILED" or
                     (task["progress"] == "PARSED" if parsed else task["progress"] == "IMPORTED")):
            return task
        if monotonic() >= deadline:
            raise ValueError(f"DEV 导入任务 {task_code} 尚未到达终态，可用 import-results 核对")
        sleep(0.8)


def import_design(record, entity):
    design = {key: value for key, value in record.items() if key != "modifytime"}
    if entity == "isc_data_copy" and isinstance(design.get("mapping_entries"), list):
        if not all(isinstance(row, dict) for row in design["mapping_entries"]):
            raise ValueError("DTS 方案映射行格式无效")
        # Older DTS packages can omit these optional columns. The platform re-exports them as empty.
        design["mapping_entries"] = [
            {key: value for key, value in row.items() if key not in {"op", "privacy_num"} or value != ""}
            for row in design["mapping_entries"]
        ]
    return design


def webapi_import_dts(args, read_record, *, entity=ENTITY, prefix="webapi"):
    from psycopg2 import sql

    path = args.file.absolute()
    if path.suffix.lower() != ".dts" or not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("请传入不超过 50 MB 的原生 DTS 文件")
    if not 1 <= args.verify_timeout <= 600:
        raise ValueError("导入等待须在 1 至 600 秒之间")
    content = path.read_bytes()
    package = parse_webapi_dts(content, args.code, entity=entity)
    expected = import_design(package, entity)
    before = read_record(args.code)
    if before and not (args.replace or args.parse_only):
        raise ValueError("DEV 已有同编号资源，覆盖时请指定 --replace")
    if before and str(package.get("id")) != before["id"]:
        raise ValueError("DTS 主资源内码与 DEV 对象不一致")
    package_id = str(package.get("id", ""))
    if not re.fullmatch(r"[1-9][0-9]{0,18}", package_id) or int(package_id) > 2**63 - 1:
        raise ValueError("DTS 未包含有效的主资源内码")
    with cursor(route_database("eip")) as query:
        query.execute(sql.SQL("SELECT fnumber FROM {} WHERE fid = %s").format(sql.Identifier("public", IMPORT_TABLES[entity])),
                      (int(package_id),))
        conflict = query.fetchone()
        if conflict and conflict["fnumber"] != args.code:
            raise ValueError("DTS 内码已被其他 DEV 对象使用")
    digest = hashlib.sha256(content).hexdigest()
    steps = invoke(prefix + "-import-parse", args.timeout, context={"entity": entity, "path": str(path), "sha256": digest})
    parsed = next((step for step in steps if step.get("step") == prefix + "-import-parse-started"), None)
    if not parsed:
        raise ValueError("DEV 未确认新建 DTS 解析任务")
    task = wait_import_task(parsed["task"], args.verify_timeout, parsed=True, entity=entity)
    print(json.dumps({"step": prefix + "-import-preview", **task}, ensure_ascii=False))
    resources = task["resources"]
    expected_operation = "UPDATE" if before else "INSERT"
    if (task["state"] != "READY" or len(resources) != 1 or resources[0]["code"] != args.code or
            not str(resources[0]["type"]).endswith(f"({entity})") or
            resources[0]["operation"] != expected_operation or resources[0]["state"] != "READY" or
            any(row["operation"] != "INSERT" or row["state"] == "FAILED" for row in task["references"])):
        raise ValueError("DEV 解析结果中的主资源或引用资源操作与预期不符")
    if args.parse_only:
        return 0
    if read_record(args.code) != before:
        raise ValueError(f"DEV 目标在解析后发生变化，本次未提交导入（任务 {task['task']}）")
    invoke(prefix + "-import-apply", args.timeout, context={"entity": entity, "task": task["task"], "id": task["id"], "code": args.code})
    completed = wait_import_task(task["task"], args.verify_timeout, parsed=False, entity=entity)
    print(json.dumps({"step": prefix + "-import-result", **completed}, ensure_ascii=False))
    if (completed["state"] != "SUCCESS" or completed["resources"] != [{**resources[0], "state": "SUCCESS"}] or
            any(row["state"] not in {"SUCCESS", "OMITTED"} for row in completed["references"])):
        raise ValueError("DEV 导入任务未成功写入指定资源")
    record = read_record(args.code)
    if not record or record["code"] != args.code or str(record["id"]) != package_id:
        raise ValueError("DEV 导入后没有回读到指定资源")
    with TemporaryDirectory(prefix="kingdee-api-readback-") as directory:
        saved = Path(directory) / "readback.dts"
        export_integration_resource(saved, args.timeout, entity, record["id"], record["code"], discard_after_verify=True)
        actual = parse_webapi_dts(saved.read_bytes(), args.code, entity=entity)
        if import_design(actual, entity) != expected:
            raise ValueError("DEV 导入后的原生 DTS 与提交配置不一致")
    print(json.dumps({"step": prefix + "-import-verified", "task": completed["task"], "code": record["code"],
                      "id": record["id"], "sha256": digest}, ensure_ascii=False))
    return 0


def webapi_import_results(args, *, entity=ENTITY, prefix="webapi"):
    if not 1 <= args.limit <= 100:
        raise ValueError("结果条数须在 1 至 100 之间")
    suffix = f"({entity})"
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT h.fbillno AS task, trim(h.fstate) AS task_state, trim(h.fprogress) AS progress,
                   trim(m.fstate) AS state, trim(m.foperation) AS operation, h.fmodifytime::text AS modified
            FROM public.t_iscb_dts_imp_header h JOIN public.t_iscb_dts_imp_mrs2 m ON m.fid = h.fid
            WHERE right(h.fres_type, %s) = %s AND m.fnumber = %s
              AND (%s IS NULL OR h.fbillno = %s) AND (%s IS NULL OR m.fstate = %s)
            ORDER BY h.fmodifytime DESC, h.fid DESC LIMIT %s
        """, (len(suffix), suffix, args.code, args.task, args.task, args.state, args.state, args.limit))
        results = [dict(row) for row in query]
    print(json.dumps({"step": prefix + "-import-results", "code": args.code, "results": results}, ensure_ascii=False))
    return 0
