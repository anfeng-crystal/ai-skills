"""Read DEV integration details within a verified execution scope."""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from database import route_database, cursor
from integrationattachments import attachment_info
from integrationtimestamps import timestamp_logs
from runner import invoke


def add_execution_modes(modes, handler):
    for mode, help_text in (
        ("execution-logs", "读取启动方案本次执行的明细日志"),
        ("execution-attachment-logs", "读取启动方案本次执行的附件集成日志"),
        ("execution-attachments", "读取本次执行日志关联的附件信息"),
        ("execution-timestamp-logs", "读取仍归属本次执行的源记录时间戳"),
        ("execution-relations", "读取执行关联的源单和目标单"),
        ("execution-oid-mapping", "核对同次执行的源和目标单据 ID 映射"),
    ):
        parser = modes.add_parser(mode, help=help_text)
        parser.add_argument("code", help="启动方案编码")
        parser.add_argument("execution", help="该启动方案的执行 ID")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(verify_timeout=0, handler=handler)
    logs = modes.choices["execution-logs"]
    logs.add_argument("--expect-error", help="应出现在本页 DEV 执行失败详情中的字面文本")
    logs.add_argument("--state", choices=("S", "F", "G", "N", "I", "R"), help="按 DEV 状态码过滤")
    logs.add_argument("--start", help="起始时间，带时区的 ISO 8601")
    logs.add_argument("--end", help="结束时间，带时区的 ISO 8601，右边界不含")
    attachments = modes.choices["execution-attachment-logs"]
    attachments.add_argument("--state", choices=("C", "R", "S", "F", "I", "K"), help="按附件状态码过滤")
    attachments.add_argument("--name", help="匹配原生附件日志名称，例如不含扩展名的 devcli-attach")
    attachments.add_argument("--attachment-id", help="匹配附件信息 ID")
    attachments.add_argument("--start", help="起始时间，带时区的 ISO 8601")
    attachments.add_argument("--end", help="结束时间，带时区的 ISO 8601，右边界不含")
    attachment_records = modes.choices["execution-attachments"]
    attachment_records.add_argument("--name", help="匹配原生附件信息名称，文件类型单独返回")
    attachment_records.add_argument("--attachment-id", help="匹配附件信息 ID")
    attachment_records.add_argument("--source-number", help="匹配完整源单编码")
    attachment_records.add_argument("--source-id", help="匹配完整源单内码")
    timestamps = modes.choices["execution-timestamp-logs"]
    add_timestamp_filters(timestamps)
    relations = modes.choices["execution-relations"]
    relations.add_argument("--role", choices=("source", "target"))
    relations.add_argument("--number", help="匹配完整单据编码")
    for parser, default in ((logs, 100), (attachments, 50), (attachment_records, 50), (relations, 50)):
        parser.add_argument("--limit", type=int, default=default)
        parser.add_argument("--offset", type=int, default=0)
    mapping = modes.choices["execution-oid-mapping"]
    mapping.add_argument("--source-oid", required=True)
    mapping.add_argument("--target-oid", required=True)


def add_timestamp_list_mode(modes):
    parser = modes.add_parser("timestamp-logs", help="查询 DEV 源记录当前的时间戳日志")
    add_timestamp_filters(parser)
    parser.set_defaults(execution=None, timeout=65, verify_timeout=0, handler=show_current_timestamps)
    delete = modes.add_parser("timestamp-log-delete", help="通过 DEV 原生列表删除指定的时间戳日志")
    delete.add_argument("id", help="要删除的时间戳日志 ID")
    delete.add_argument("--source-id", help="同时核对源单主键")
    delete.add_argument("--timeout", type=int, default=65)
    delete.set_defaults(verify_timeout=0, handler=delete_timestamp_log)


def add_timestamp_filters(parser):
    parser.add_argument("--id", help="匹配时间戳日志 ID")
    parser.add_argument("--connection", help="匹配 DEV 连接配置编码")
    parser.add_argument("--repository", help="匹配原生时间戳日志的数据表标识")
    parser.add_argument("--source-id", help="匹配源单主键")
    parser.add_argument("--candidate-values", help="匹配完整候选键值")
    parser.add_argument("--start", help="集成时间起点，带时区的 ISO 8601")
    parser.add_argument("--end", help="集成时间终点，带时区的 ISO 8601，右边界不含")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)


def show_current_timestamps(args):
    with cursor(route_database("eip")) as query:
        result = read_timestamps(query, args)
    print(json.dumps(result, ensure_ascii=False))
    return 0


def read_timestamps(query, args):
    validate_page(args)
    if args.id is not None and (not re.fullmatch(r"[1-9][0-9]{0,18}", args.id) or int(args.id) > 2**63 - 1):
        raise ValueError("时间戳日志 ID 格式无效")
    start, end = execution_time(args.start), execution_time(args.end)
    if start is not None and end is not None and start >= end:
        raise ValueError("时间戳日志结束时间须晚于起始时间")
    return timestamp_logs(query, args, start, end)


def timestamp_log_identity(log_id):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT trim(foid) AS source_id FROM public.t_iscb_data_ts_log WHERE fid = %s", (log_id,))
        row = query.fetchone()
    return row["source_id"] if row else None


def delete_timestamp_log(args):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", args.id) or int(args.id) > 2**63 - 1:
        raise ValueError("时间戳日志 ID 格式无效")
    source_id = timestamp_log_identity(args.id)
    if source_id is None or args.source_id is not None and args.source_id != source_id:
        raise ValueError("DEV 未回读到匹配的时间戳日志和源单主键")
    invoke("data-timestamp-log-delete", args.timeout, context={"id": args.id, "sourceId": source_id})
    if timestamp_log_identity(args.id) is not None:
        raise ValueError("DEV 未确认删除该时间戳日志")
    print(json.dumps({"step": "data-integration-timestamp-log-deleted", "id": args.id}, ensure_ascii=False))
    return 0


def verify_execution(query, trigger, execution):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", execution) or int(execution) > 2**63 - 1:
        raise ValueError("执行 ID 格式无效")
    query.execute("""
        SELECT 1 FROM public.t_isc_data_copy_execution
        WHERE fid = %s AND fdata_copy_trigger = %s AND fdata_copy_schama = %s
    """, (execution, trigger["id"], trigger["plan_id"]))
    if not query.fetchone():
        raise ValueError("执行 ID 不属于该 DEV 启动方案")


def execution_time(value):
    if value is None:
        return None
    time = datetime.fromisoformat(value)
    if time.utcoffset() is None:
        raise ValueError("执行日志时间必须包含时区")
    return time.astimezone(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)


def validate_page(args):
    if not 1 <= args.limit <= 200 or not 0 <= args.offset <= 100_000:
        raise ValueError("每页允许 1 至 200 条，偏移须在 0 至 100000 之间")


def read_execution_logs(query, args):
    validate_page(args)
    start, end = execution_time(args.start), execution_time(args.end)
    if start is not None and end is not None and start >= end:
        raise ValueError("执行日志结束时间须晚于起始时间")
    query.execute("""
        SELECT fid::text AS id, trim(fstate) AS state, fcreated_time::text AS created,
               substring(fmessage_tag from 'traceId:([0-9a-fA-F]{8,32})') AS trace_id,
               fmessage_tag AS details
        FROM public.t_isc_data_copy_exec_log WHERE fdata_copy_execution = %s
          AND (%s::text IS NULL OR trim(fstate) = %s)
          AND (%s::timestamp IS NULL OR fcreated_time >= %s)
          AND (%s::timestamp IS NULL OR fcreated_time < %s)
        ORDER BY fcreated_time DESC, fid DESC LIMIT %s OFFSET %s
    """, (args.execution, args.state, args.state, start, start, end, end, args.limit + 1, args.offset))
    rows = [dict(row) for row in query]
    matched = False
    for row in rows[:args.limit]:
        details = row.pop("details") or ""
        matched = matched or bool(args.expect_error and row["state"] == "F" and args.expect_error in details)
    if args.expect_error and not matched:
        raise ValueError("未回读到预期的 DEV 执行失败详情")
    return {"step": "data-integration-execution-logs", "logs": rows[:args.limit], "has_more": len(rows) > args.limit}


def read_relations(query, trigger, args):
    validate_page(args)
    role = {"source": "1", "target": "2"}.get(args.role)
    query.execute("""
        SELECT trim(foid) AS oid, trim(fnumber) AS number, trim(frole) AS role,
               trim(fstatus) AS status, ftime::text AS time, flog_id::text AS log_id
        FROM public.t_iscb_bill_log_relation
        WHERE ftask = %s AND ftrigger = %s AND fschema = %s
          AND (%s::text IS NULL OR trim(frole) = %s) AND (%s::text IS NULL OR trim(fnumber) = %s)
        ORDER BY ftime DESC, frole, foid LIMIT %s OFFSET %s
    """, (args.execution, trigger["id"], trigger["plan_id"], role, role, args.number, args.number,
          args.limit + 1, args.offset))
    rows = [dict(row) for row in query]
    return {"step": "data-integration-execution-relations", "rows": rows[:args.limit],
            "has_more": len(rows) > args.limit}


def read_oid_mapping(query, trigger, args):
    query.execute("""
        SELECT DISTINCT trim(fsource_oid) AS source_oid, trim(ftarget_oid) AS target_oid,
               fcreated_time AS created_epoch_ms
        FROM public.t_iscb_oid_lookup AS mapping
        WHERE trim(fsource_oid) = %s AND trim(ftarget_oid) = %s
          AND EXISTS (SELECT 1 FROM public.t_iscb_bill_log_relation AS r
              WHERE r.ftask = %s AND r.ftrigger = %s AND r.fschema = %s AND trim(r.frole) = '1'
                AND r.fsystem = mapping.fsource_system AND trim(r.foid) = trim(mapping.fsource_oid))
          AND EXISTS (SELECT 1 FROM public.t_iscb_bill_log_relation AS r
              WHERE r.ftask = %s AND r.ftrigger = %s AND r.fschema = %s AND trim(r.frole) = '2'
                AND r.fsystem = mapping.ftarget_system AND trim(r.foid) = trim(mapping.ftarget_oid))
        ORDER BY created_epoch_ms DESC LIMIT 2
    """, (args.source_oid, args.target_oid, args.execution, trigger["id"], trigger["plan_id"],
          args.execution, trigger["id"], trigger["plan_id"]))
    rows = [dict(row) for row in query]
    if len(rows) != 1:
        raise ValueError("这次执行中未查到唯一的源和目标单据 ID 映射")
    return {"step": "data-integration-execution-oid-mapping", **rows[0]}


def read_execution_detail(trigger, args):
    with cursor(route_database("eip")) as query:
        verify_execution(query, trigger, args.execution)
        if args.mode == "execution-logs":
            data = read_execution_logs(query, args)
        elif args.mode == "execution-attachment-logs":
            data = read_attachment_logs(query, trigger, args)
        elif args.mode == "execution-attachments":
            validate_page(args)
            data = attachment_info(query, trigger, args)
        elif args.mode == "execution-timestamp-logs":
            data = read_timestamps(query, args)
        elif args.mode == "execution-relations":
            data = read_relations(query, trigger, args)
        else:
            data = read_oid_mapping(query, trigger, args)
    print(json.dumps({"execution": args.execution, **data}, ensure_ascii=False))
    return 0


def read_attachment_logs(query, trigger, args):
    validate_page(args)
    start, end = execution_time(args.start), execution_time(args.end)
    if start is not None and end is not None and start >= end:
        raise ValueError("附件日志结束时间须晚于起始时间")
    query.execute("""
        SELECT fid::text AS id, trim(fstate) AS state, trim(fattachid) AS attachment_id,
               fattachname AS name, trim(fbytes) AS bytes, fprogress AS progress,
               fstart_time::text AS started, fend_time::text AS ended, felapsed_time AS elapsed,
               substring(ferror_tag from 'traceId:([0-9a-fA-F]{8,32})') AS trace_id
        FROM public.t_isc_attach_log
        WHERE ftask = %s AND ftrigger = %s AND fschema = %s
          AND (%s::text IS NULL OR trim(fstate) = %s)
          AND (%s::text IS NULL OR fattachname = %s)
          AND (%s::text IS NULL OR trim(fattachid) = %s)
          AND (%s::timestamp IS NULL OR fstart_time >= %s)
          AND (%s::timestamp IS NULL OR fstart_time < %s)
        ORDER BY fstart_time DESC NULLS LAST, fid DESC LIMIT %s OFFSET %s
    """, (args.execution, trigger["id"], trigger["plan_id"], args.state, args.state,
          args.name, args.name, args.attachment_id, args.attachment_id, start, start, end, end,
          args.limit + 1, args.offset))
    rows = [dict(row) for row in query]
    return {"step": "data-integration-execution-attachment-logs", "logs": rows[:args.limit],
            "has_more": len(rows) > args.limit}
