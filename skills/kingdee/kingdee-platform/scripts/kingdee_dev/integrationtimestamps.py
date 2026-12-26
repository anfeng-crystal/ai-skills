"""Configure and read timestamp tracking for DEV integration executions."""
from argparse import BooleanOptionalAction
import re

from database import route_database, cursor
from integrationobjects import integration_entity


def add_trigger_tracking(parser):
    parser.add_argument("--timestamp-field", help="源对象属性路径，用于判断源记录是否变更")
    parser.add_argument("--trace-all", action=BooleanOptionalAction, default=None, help="保存全部执行日志")


def trigger_tracking_options(args, plan):
    options = {"trace_all": args.trace_all} if args.trace_all is not None else {}
    field = args.timestamp_field
    if field is None:
        return options
    if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", field) or len(field) > 200:
        raise ValueError("时间戳属性须填写 DEV 源对象字段路径")
    source = integration_entity(plan["source_system"], plan["source_entity"])
    if not source:
        raise ValueError("DEV 启动方案没有可验证的源对象")
    verify_timestamp_path(source["id"], field)
    return {**options, "timestamp_field": field}


def verify_timestamp_path(source_id, field):
    names = field.split(".")
    with cursor(route_database("eip")) as query:
        query.execute("""
            WITH RECURSIVE path(depth, schema_id, field_type, next_schema) AS (
                SELECT 1, p.fid, trim(p.fdata_type), trim(p.fdata_schema)
                FROM public.t_isc_dataproperty p WHERE p.fid = %s AND p.fname = (%s::text[])[1]
                UNION ALL
                SELECT path.depth + 1, p.fid, trim(p.fdata_type), trim(p.fdata_schema)
                FROM path
                JOIN public.t_isc_dataschema s ON s.fnumber = path.next_schema
                JOIN public.t_isc_dataproperty p ON p.fid = s.fid AND p.fname = (%s::text[])[path.depth + 1]
            ) SELECT DISTINCT field_type FROM path WHERE depth = %s
        """, (source_id, names, names, len(names)))
        fields = {row["field_type"] for row in query}
    if len(fields) != 1 or fields & {"ENTRIES", "REF"}:
        raise ValueError("时间戳属性未匹配到 DEV 源对象上的单值字段")


def timestamp_logs(query, args, start, end):
    query.execute("""
        SELECT l.fid::text AS id, s.fnumber AS connection, trim(l.frepository) AS repository,
               trim(l.foid) AS source_id, trim(l.fjudgefields) AS candidate_values,
               nullif(trim(l.ftimestamp), '') AS timestamp_value,
               l.ftask_id::text AS execution_id, l.ftime::text AS synchronized
        FROM public.t_iscb_data_ts_log l
        LEFT JOIN public.t_isc_database_link s ON s.fid = l.fsystem_id
        WHERE (%s::bigint IS NULL OR l.ftask_id = %s)
          AND (%s::bigint IS NULL OR l.fid = %s)
          AND (%s::text IS NULL OR s.fnumber = %s)
          AND (%s::text IS NULL OR trim(l.frepository) = %s)
          AND (%s::text IS NULL OR trim(l.foid) = %s)
          AND (%s::text IS NULL OR trim(l.fjudgefields) = %s)
          AND (%s::timestamp IS NULL OR l.ftime >= %s)
          AND (%s::timestamp IS NULL OR l.ftime < %s)
        ORDER BY l.ftime DESC NULLS LAST, l.fid DESC LIMIT %s OFFSET %s
    """, (args.execution, args.execution, args.id, args.id, args.connection, args.connection,
          args.repository, args.repository, args.source_id, args.source_id, args.candidate_values,
          args.candidate_values, start, start, end, end, args.limit + 1, args.offset))
    rows = [dict(row) for row in query]
    step = "data-integration-execution-timestamp-logs" if args.execution else "data-integration-timestamp-logs"
    return {"step": step, "logs": rows[:args.limit],
            "has_more": len(rows) > args.limit}
