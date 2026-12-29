"""Inspect and wait for DEV source-batch runs and all child executions."""
import json
from time import monotonic, sleep

from database import route_database, cursor
from integrationlogs import validate_page


STAGE_STATES = ("C", "R", "S", "F", "X", "W")


def validate_source_batch(kind, value):
    if kind != "manual" or not 0 <= value <= 100_000:
        raise ValueError("源单批量大小仅适用于人工启动，取值范围为 0 至 100000")


def add_batch_mode(modes, handler):
    parser = modes.add_parser("trigger-batches", help="查看启动方案分批结果及其子执行")
    parser.add_argument("code", help="启动方案编码")
    parser.add_argument("--stage", help="指定分批结果 ID 时同时回读子执行")
    parser.add_argument("--state", choices=STAGE_STATES)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.set_defaults(timeout=65, verify_timeout=0, handler=handler)


def stages(query, trigger, *, stage=None, state=None, limit=50, offset=0):
    query.execute("""
        SELECT fid::text AS id, trim(fnumber) AS code, trim(fstate) AS state,
               fbegin_time::text AS started, fend_time::text AS ended,
               ftotal_count AS total, ftotal_batch AS batches,
               ftotal_success AS staged_success, ftotal_failed AS staged_failed
        FROM public.t_isc_data_copy_taskstage
        WHERE fdata_trigger = %s AND fdata_copy = %s
          AND (%s::bigint IS NULL OR fid = %s) AND (%s::text IS NULL OR trim(fstate) = %s)
        ORDER BY fid DESC LIMIT %s OFFSET %s
    """, (trigger["id"], trigger["plan_id"], stage, stage, state, state, limit, offset))
    return [dict(row) for row in query]


def batch_totals(query, trigger, stage):
    query.execute("""
        SELECT count(*) AS children,
               count(*) FILTER (WHERE trim(fstate) IN ('S', 'F', 'X', 'P', 'I')) AS finished,
               count(*) FILTER (WHERE trim(fstate) = 'S') AS successful_batches,
               coalesce(sum(ftotal_count), 0)::bigint AS total,
               coalesce(sum(fsuccess_count), 0)::bigint AS success,
               coalesce(sum(ffailed_count), 0)::bigint AS failed,
               coalesce(sum(fignored_count), 0)::bigint AS ignored
        FROM public.t_isc_data_copy_execution
        WHERE ftaskstage = %s AND fdata_copy_trigger = %s AND fdata_copy_schama = %s
    """, (stage, trigger["id"], trigger["plan_id"]))
    return dict(query.fetchone())


def show_batches(trigger, args):
    validate_page(args)
    with cursor(route_database("eip")) as query:
        if args.stage is None:
            rows = stages(query, trigger, state=args.state, limit=args.limit + 1, offset=args.offset)
            result = {"stages": rows[:args.limit], "has_more": len(rows) > args.limit}
        else:
            if not args.stage.isascii() or not args.stage.isdecimal() or not 0 < int(args.stage) < 2**63:
                raise ValueError("分批结果 ID 格式无效")
            matching = stages(query, trigger, stage=args.stage, state=args.state, limit=1)
            if not matching:
                raise ValueError("未找到该启动方案下符合条件的分批结果")
            totals = batch_totals(query, trigger, args.stage)
            query.execute("""
                SELECT fid::text AS id, trim(fnumber) AS code, trim(fstate) AS state,
                       ftotal_count AS total, fsuccess_count AS success, ffailed_count AS failed,
                       fignored_count AS ignored
                FROM public.t_isc_data_copy_execution
                WHERE ftaskstage = %s AND fdata_copy_trigger = %s AND fdata_copy_schama = %s
                ORDER BY fid LIMIT %s OFFSET %s
            """, (args.stage, trigger["id"], trigger["plan_id"], args.limit + 1, args.offset))
            rows = [dict(row) for row in query]
            result = {"stage": matching[0], "totals": totals, "executions": rows[:args.limit],
                      "has_more": len(rows) > args.limit}
    print(json.dumps({"step": "data-integration-trigger-batches", "trigger": args.code, **result}, ensure_ascii=False))
    return 0


def latest_stage_id(trigger):
    with cursor(route_database("eip")) as query:
        rows = stages(query, trigger, limit=1)
    return int(rows[0]["id"]) if rows else 0


def wait_for_batch(trigger, args, previous=None):
    deadline = monotonic() + args.verify_timeout
    while True:
        with cursor(route_database("eip")) as query:
            rows = stages(query, trigger, limit=1 if previous is None else 2)
            candidates = [row for row in rows if previous is None or int(row["id"]) > previous]
            if len(candidates) > 1:
                raise ValueError("读到多个新分批结果，无法唯一确认本次执行")
            if candidates:
                stage = candidates[0]
                totals = batch_totals(query, trigger, stage["id"])
                terminal = totals["children"] == totals["finished"]
                split_finished = stage["state"] == "S" and totals["children"] == stage["batches"]
                if terminal and (split_finished or stage["state"] in {"F", "X"}):
                    passed = (split_finished and not stage["staged_failed"] and totals["total"] == stage["total"]
                              and totals["successful_batches"] == totals["children"] and not totals["failed"])
                    if args.expect_count is not None:
                        passed = passed and totals["success"] == args.expect_count
                    if args.expect_batches is not None:
                        passed = passed and totals["children"] == args.expect_batches
                    print(json.dumps({"step": "data-integration-batch-readback", "stage": stage,
                                      "totals": totals, "passed": passed}, ensure_ascii=False))
                    return 0 if passed else 1
        if monotonic() >= deadline:
            raise ValueError("未在等待期内回读到分批及全部子执行终态，请核对原分批结果后再重试")
        sleep(1)
