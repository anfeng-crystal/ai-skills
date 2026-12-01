"""Create DEV integration classifications and assign WebAPI records through the native picker."""
import json
import re

from database import route_database, cursor
from runner import invoke


ENTITY = "isc_schema_category"
CLASSIFIABLE_API_TABLES = {"isc_apic_webapi": "t_iscb_apic_webapi", "isc_apic_for_external_api": "t_iscb_external_api"}


def add_webapi_category_commands(modes):
    show = modes.add_parser("category-show", help="按编码回读 DEV 集成自定义分类")
    show.add_argument("code")
    show.set_defaults(handler=show_category, timeout=65, verify_timeout=0)
    create = modes.add_parser("category-create", help="原生新增 DEV 集成自定义分类")
    create.add_argument("code")
    create.add_argument("name")
    create.add_argument("--description", default="")
    create.add_argument("--parent", help="已有上级分类的编码")
    create.add_argument("--timeout", type=int, default=65)
    create.set_defaults(handler=create_category, verify_timeout=0)
    add_api_classify_command(modes, classify_webapis)


def add_api_classify_command(modes, handler):
    batch = modes.add_parser("classify", help="用原生批量分类给指定 DEV API 分配分类")
    batch.add_argument("category", help="目标分类编码")
    batch.add_argument("codes", nargs="+", help="一个或多个 API 登记编码")
    batch.add_argument("--timeout", type=int, default=65)
    batch.set_defaults(handler=handler, verify_timeout=0)


def category_record(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT c.fid::text AS id, c.fnumber AS code, coalesce(l.fname, c.fname) AS name,
                   coalesce(l.fdescribe, '') AS description, c.fenable AS enabled, p.fnumber AS parent
            FROM public.t_isc_schema_category c
            LEFT JOIN public.t_isc_schema_category_l l ON l.fid = c.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_isc_schema_category p ON p.fid = c.fparentid
            WHERE c.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("DEV 自定义分类编码没有唯一匹配")
    return dict(rows[0]) if rows else None


def enabled_category(code):
    result = category_record(code)
    if not result or result["enabled"] != "1":
        raise ValueError("DEV 已启用的分类编码没有唯一匹配")
    return result


def show_category(args):
    result = category_record(args.code)
    if not result:
        raise ValueError("DEV 没有指定集成自定义分类")
    print(json.dumps({"step": "webapi-category-readback", **result}, ensure_ascii=False))
    return 0


def create_category(args):
    if not re.fullmatch(r"[\w.-]{1,80}", args.code) or not args.name.strip():
        raise ValueError("请填写有效的分类编码和名称")
    if category_record(args.code):
        raise ValueError("DEV 自定义分类编码已存在")
    parent = enabled_category(args.parent) if args.parent else None
    invoke("webapi-category-create", args.timeout, context={"entity": ENTITY, "code": args.code,
           "name": args.name, "description": args.description, "parent": parent})
    result = category_record(args.code)
    expected = {"name": args.name, "description": args.description, "parent": args.parent}
    if not result or any(result[key] != value for key, value in expected.items()):
        raise ValueError("DEV 分类保存后的名称、描述或上级分类不一致")
    print(json.dumps({"step": "webapi-category-created", **result}, ensure_ascii=False))
    return 0


def registration_categories(codes, entity="isc_apic_webapi"):
    from psycopg2 import sql

    with cursor(route_database("eip")) as query:
        query.execute(sql.SQL("""
            SELECT fid::text AS id, fnumber AS code, fschema_category::text AS category
            FROM {} WHERE fnumber = ANY(%s)
        """).format(sql.Identifier("public", CLASSIFIABLE_API_TABLES[entity])), (codes,))
        rows = [dict(row) for row in query]
    if len(rows) != len(codes) or {row["code"] for row in rows} != set(codes):
        raise ValueError("至少一个 API 编码未在 DEV 中唯一匹配")
    return rows


def classify_webapis(args, *, entity="isc_apic_webapi", prefix="webapi"):
    if len(args.codes) != len(set(args.codes)):
        raise ValueError("WebAPI 编码列表含有重复项")
    category = enabled_category(args.category)
    rows = registration_categories(args.codes, entity)
    changed = [row for row in rows if row["category"] != category["id"]]
    if changed:
        invoke(prefix + "-category-assign", args.timeout, context={"entity": entity, "category": category, "records": changed})
    expected = {(row["code"], row["id"]) for row in rows}
    after = registration_categories(args.codes, entity)
    if {(row["code"], row["id"]) for row in after} != expected or any(row["category"] != category["id"] for row in after):
        raise ValueError("DEV API 分类回读与目标不一致，请先检查已生效的登记")
    print(json.dumps({"step": prefix + "-category-assigned", "category": category["code"],
                      "assigned": args.codes, "changed": [row["code"] for row in changed]}, ensure_ascii=False))
    return 0
