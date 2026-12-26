"""Run native DEV WebAPI generation and reconcile its saved registrations."""
from hashlib import file_digest
import json
from pathlib import Path

from database import route_database, cursor
from runner import invoke

DOCUMENT_TYPES = {".txt", ".pdf", ".json", ".xls", ".xlsx", ".docx", ".html"}


def add_webapi_ai_command(modes, handler):
    importer = modes.add_parser("import-ai", help="用 DEV 原生 AI 导入从附件生成 WebAPI 登记")
    importer.add_argument("code", metavar="source", help="DEV WebAPI 数据源编码")
    importer.add_argument("files", type=Path, nargs="+", help="API 文档附件")
    importer.add_argument("--expect-path", action="append", default=[], help="断言生成的请求路径，可重复传入")
    importer.add_argument("--timeout", type=int, default=150, help="等待 DEV AI 导入的秒数")
    importer.set_defaults(verify_timeout=0, handler=handler)


def read_source_registrations(source_id):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, fnumber AS code, trim(fmethod) AS method, trim(furl_path) AS path,
                   fenable AS enabled, fnot_publish = '1' AS not_publish
            FROM public.t_iscb_apic_webapi WHERE fgroupid = %s ORDER BY fid
        """, (source_id,))
        return {row["id"]: dict(row) for row in query}


def import_webapi_by_ai(args, resolve_source):
    source = resolve_source(args.code)
    documents = []
    for item in args.files:
        path = item.absolute()
        if path.suffix.lower() not in DOCUMENT_TYPES or not path.is_file() or not path.stat().st_size:
            raise ValueError("AI 导入附件须为非空的 txt、pdf、json、xls、xlsx、docx 或 html 文件")
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        documents.append({"path": str(path), "sha256": digest})
    before = read_source_registrations(source["id"])
    steps = invoke("webapi-import-ai", args.timeout, context={"source": source, "documents": documents})
    after = read_source_registrations(source["id"])
    created = [row for key, row in after.items() if key not in before]
    outcome = next((event for event in steps if event["step"] == "webapi-ai-import-outcome"), None)
    if not outcome:
        raise ValueError("DEV 未确认 AI 导入结果")
    print(json.dumps({"step": "webapi-ai-registration-readback", "source": args.code, "registrations": created},
                     ensure_ascii=False))
    if outcome.get("blocked"):
        if created:
            raise ValueError("DEV AI 导入返回拦截提示，数据源同时出现新增登记，请先核对实际来源")
        raise ValueError(outcome["blocked"])
    if len(created) != outcome["count"]:
        raise ValueError("按数据源回读的新增登记数与 DEV AI 提示不一致")
    if args.expect_path and sorted(args.expect_path) != sorted(row["path"] or "" for row in created):
        raise ValueError("DEV AI 生成的请求路径与断言不一致")
    return 0
