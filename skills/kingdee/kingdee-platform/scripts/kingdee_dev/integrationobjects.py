"""Inspect table integration objects and manage entity integration objects."""
import json
import re

from database import route_database, cursor, runtime_entity
from runner import invoke
from valuerules import source_ids


def add_integration_object_command(commands):
    menu = commands.add_parser("integration-object", help="登记实体集成对象，核对实体或数据表集成对象")
    menu.add_argument("mode", choices=("show-table", "ensure-entity", "show-entity", "sync-entity"))
    menu.add_argument("form", help="运行期业务对象标识或数据表全名（含已登记的库路由）")
    menu.add_argument("--system", required=True, help="数据源编码")
    menu.add_argument("--expect-property", action="append", default=[], help="回读并断言顶层属性名，可重复指定")
    menu.add_argument("--timeout", type=int, default=60)
    menu.set_defaults(verify_timeout=0, handler=run_integration_object)


def integration_entity(system, fullname):
    return read_object(system, fullname, "ENTITY")


def read_object(system, fullname, kind):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT b.fid::text AS id, b.fnumber AS code, b.ffull_name AS entity, b.ftable_name AS table,
                   b.fis_init AS initialized, b.fstate AS state,
                   (SELECT count(*) FROM public.t_isc_dataproperty p WHERE p.fid = b.fid) AS properties
            FROM public.t_isc_dataschema b
            JOIN public.t_isc_datasource s ON s.fid = b.fgroupid
            WHERE s.fnumber = %s AND b.ftype = %s
              AND lower(CASE WHEN b.ftype = 'TABLE' THEN b.ftable_name ELSE b.ffull_name END) = lower(%s)
            LIMIT 2
        """, (system, kind, fullname))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("指定数据源下的同类型集成对象存在多条记录")
    return dict(rows[0]) if rows else None


def run_integration_object(args):
    table = args.mode == "show-table"
    if table:
        if not re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_]*\.)?[A-Za-z_][A-Za-z0-9_]*(?:@[A-Za-z0-9_]+)?", args.form):
            raise ValueError("数据表名称无效")
    elif not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,100}", args.form):
        raise ValueError("业务对象标识无效")
    expected = {key.strip() for key in args.expect_property}
    if "" in expected:
        raise ValueError("预期属性名不能为空")
    row = read_object(args.system, args.form, "TABLE") if table else integration_entity(args.system, args.form)
    if not row and args.mode == "ensure-entity":
        entity = runtime_entity(args.form)
        system_id = source_ids(args.system, args.system)[args.system]
        name = entity.get("DisplayName", {}).get("zh_CN")
        if not name:
            raise ValueError("DEV 运行期实体未返回中文名称")
        invoke("integration-object-create-entity", args.timeout, context={"entity": args.form,
               "name": name, "system": {"code": args.system, "id": system_id}})
        row = integration_entity(args.system, args.form)
    if not row:
        raise ValueError("指定数据源下未找到该数据表集成对象" if table else "目标系统连接下未找到该实体集成对象")
    if args.mode == "sync-entity" or (
        args.mode == "ensure-entity" and (not row["properties"] or str(row["initialized"]) != "1")
    ):
        original_id = row["id"]
        invoke("integration-object-sync-entity", args.timeout, context=row)
        row = integration_entity(args.system, args.form)
        if not row or row["id"] != original_id:
            raise ValueError("刷新后集成对象身份发生变化，请复核同一连接和实体")
    verified = bool(row and row["properties"] and str(row["initialized"]) == "1")
    if table:
        row["fullName"] = row.pop("entity")
        # A custom table (Z) can be initialized before it has any field definitions.
        with cursor(route_database("eip")) as query:
            query.execute("""
                SELECT fname FROM public.t_isc_dataproperty
                WHERE fid = %s AND fis_primary_key = '1' ORDER BY fseq
            """, (row["id"],))
            row["primaryKeys"] = [item["fname"] for item in query]
        verified = verified and (row["state"] == "S" or (
            row["state"] == "Z" and bool((row["fullName"] or "").strip()) and bool(row["primaryKeys"])
        ))
    missing = expected
    if row and expected:
        with cursor(route_database("eip")) as query:
            query.execute("SELECT fname FROM public.t_isc_dataproperty WHERE fid = %s AND fname = ANY(%s)",
                          (row["id"], sorted(expected)))
            missing = expected - {item["fname"] for item in query}
        verified = verified and not missing
    print(json.dumps({"step": "integration-table-readback" if table else "integration-entity-readback", "system": args.system,
                      "verified": verified, "missingProperties": sorted(missing), **(row or {})}, ensure_ascii=False))
    return 0 if verified else 1
