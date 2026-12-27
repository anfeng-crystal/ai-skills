"""Create a linked pair in the DEV built-in unit-test business objects."""
import json
import mimetypes
from pathlib import Path
import re

from bills import bill_context, bill_rows
from packages import file_sha256
from database import cursor, route_database
import environment
from environment import profile
from runner import invoke


BASE = "isc_unittest_demo_base"
BILL = "isc_unittest_demo_bill"


def add_fixture_command(commands):
    parser = commands.add_parser("test-fixture", help="在所选环境的单元测试对象中新建和核对一组关联记录")
    parser.add_argument("mode", choices=("create", "show", "create-panel", "verify-panel"))
    parser.add_argument("code", help="DEVCLI- 开头的测试批次编码")
    parser.add_argument("--base-name", help="新建基础资料的名称，缺省使用该记录的编码")
    parser.add_argument("--attachment", type=Path, help="上传至测试单据分录或附件面板")
    parser.add_argument("--timeout", type=int, default=60)
    parser.set_defaults(verify_timeout=0, handler=run_fixture)


def fixture_state(code):
    base_key, bill_key = f"{code}-BASE", f"{code}-BILL"
    base = bill_rows(bill_context(BASE), [base_key])
    if len(base) > 1:
        raise ValueError("平台测试基础资料编码存在多条记录")
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid, fbillno AS number, ftestbase AS base_id
            FROM public.t_isc_unittest_demo_bill WHERE fbillno = %s LIMIT 2
        """, (bill_key,))
        bills = [dict(row) for row in query.fetchall()]
    if len(bills) > 1:
        raise ValueError("平台测试单据编码存在多条记录")
    return base, bills


def run_fixture(args):
    code = args.code
    if not re.fullmatch(r"DEVCLI-[A-Za-z0-9-]{2,30}", code):
        raise ValueError("测试批次编码须以 DEVCLI- 开头")
    if args.base_name is not None and (args.mode != "create" or not args.base_name.strip()):
        raise ValueError("--base-name 仅用于新建测试记录，且名称不能为空")
    attachment = None
    if args.attachment is not None:
        path = args.attachment.absolute()
        if args.mode == "show" or not path.is_file() or not 0 < path.stat().st_size <= 50 * 1024 * 1024:
            raise ValueError("--attachment 用于新建或核对附件内容，文件须存在且不超过 50 MB")
        digest = file_sha256(path)
        attachment = {"path": str(path), "name": path.name, "bytes": path.stat().st_size,
                      "type": mimetypes.guess_type(path)[0] or "application/octet-stream", "sha256": digest}
    if args.mode in {"create-panel", "verify-panel"}:
        return panel_fixture(code, attachment, args.timeout, create=args.mode == "create-panel")
    base, bills = fixture_state(code)
    if args.mode == "create":
        if base or bills:
            raise ValueError("该所选环境的批次已有记录，请用 test-fixture show 核对")
        invoke("test-fixture-create-base", args.timeout, context={"code": f"{code}-BASE", "form": BASE,
               "name": args.base_name if args.base_name is not None else f"{code}-BASE"})
        base, bills = fixture_state(code)
        if len(base) != 1 or base[0]["fstatus"] != "C" or base[0]["fenable"] != "1":
            raise ValueError("单元测试基础资料未进入可供测试单据引用的审核启用状态")
        invoke("test-fixture-create-bill", args.timeout, context={
            "code": f"{code}-BILL", "form": BILL, "baseId": str(base[0]["fid"]), "attachment": attachment,
        })
        base, bills = fixture_state(code)
    linked = len(base) == 1 and len(bills) == 1 and bills[0]["base_id"] == base[0]["fid"]
    if linked and attachment:
        verify_fixture_attachment(bills[0]["fid"], attachment["name"], attachment["bytes"])
    print(json.dumps({"step": "test-fixture-readback", "batch": code, "base": len(base), "bill": len(bills),
                      "relationship_verified": linked}, ensure_ascii=False))
    return 0 if linked else 1


def verify_fixture_attachment(bill_id, name, size):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT a.fid::text AS id, a.fname AS name, a.fsize AS bytes
            FROM public.t_isc_unittest_entry e
            JOIN public.t_isc_unit_entry_field f ON f.fentryid = e.fentryid
            JOIN public.t_bd_attachment a ON a.fid = f.fbasedataid
            WHERE e.fid = %s AND a.fname = %s LIMIT 2
        """, (bill_id, name))
        rows = [dict(row) for row in query]
    if len(rows) != 1 or rows[0]["bytes"] != size:
        raise ValueError("平台测试单据未回读到名称和长度相符的唯一分录附件")
    print(json.dumps({"step": "test-fixture-attachment-readback", **rows[0]}, ensure_ascii=False))


def panel_fixture(code, attachment, timeout, *, create):
    if not attachment:
        raise ValueError("附件面板命令需要 --attachment")
    form = profile().get("attachmentPanelForm")
    if not isinstance(form, str) or not form.strip():
        raise ValueError(f"请在项目 config/kingdee-cli.{environment.selected}.json 指定测试用 attachmentPanelForm")
    entity = bill_context(form)
    bills = bill_rows(entity, [code])
    if create:
        if bills:
            raise ValueError("附件测试单据编码已存在，请先核对目标记录")
        invoke("test-fixture-create-panel", timeout, context={"code": code, "form": form,
               "app": entity["app"], "attachment": attachment})
        bills = bill_rows(entity, [code])
    if len(bills) != 1:
        raise ValueError("平台附件测试单据编码未匹配到唯一记录")
    with cursor(route_database("sys")) as query:
        query.execute("""
            SELECT fid::text AS id, fattachmentname AS name, trim(fattachmentsize) AS bytes
            FROM public.t_bas_attachment WHERE finterid = %s AND fbilltype = %s
              AND fattachmentpanel = 'attachmentpanel' AND fattachmentname = %s LIMIT 2
        """, (str(bills[0]["fid"]), form, attachment["name"]))
        rows = [dict(row) for row in query]
    if len(rows) != 1 or rows[0]["bytes"] != str(attachment["bytes"]):
        raise ValueError("平台附件测试单据未回读到名称和长度相符的唯一面板附件")
    print(json.dumps({"step": "test-fixture-panel-readback", "code": code, **rows[0]}, ensure_ascii=False))
    if not create:
        invoke("test-fixture-verify-panel", timeout, context={"code": code, "form": form,
               "id": str(bills[0]["fid"]), "attachment": {**attachment, "id": rows[0]["id"]}},
               discardAfterVerify=True)
    return 0
