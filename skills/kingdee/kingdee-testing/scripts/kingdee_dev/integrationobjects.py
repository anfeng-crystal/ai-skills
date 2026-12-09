"""Read, register or refresh entity integration objects."""
import json
import re

from database import route_database, cursor, runtime_entity
from runner import invoke
from valuerules import source_ids


def add_integration_object_command(commands):
    menu = commands.add_parser("integration-object", help="为数据集成准备并验证实体集成对象")
    menu.add_argument("mode", choices=("ensure-entity", "show-entity", "sync-entity"))
    menu.add_argument("form", help="运行期业务对象标识")
    menu.add_argument("--system", required=True, help="目标系统连接编码")
    menu.add_argument("--expect-property", action="append", default=[], help="回读并断言顶层属性名，可重复指定")
    menu.add_argument("--timeout", type=int, default=60)
    menu.set_defaults(verify_timeout=0, handler=run_integration_object)


def integration_entity(system, fullname):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT b.fid::text AS id, b.fnumber AS code, b.ffull_name AS entity, b.ftable_name AS table,
                   b.fis_init AS initialized, b.fstate AS state,
                   (SELECT count(*) FROM public.t_isc_dataproperty p WHERE p.fid = b.fid) AS properties
            FROM public.t_isc_dataschema b
            JOIN public.t_isc_datasource s ON s.fid = b.fgroupid
            WHERE s.fnumber = %s AND b.ftype = 'ENTITY' AND lower(b.ffull_name) = lower(%s) LIMIT 2
        """, (system, fullname))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("目标系统连接下的实体集成对象存在多条记录")
    return dict(rows[0]) if rows else None


def run_integration_object(args):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{1,100}", args.form):
        raise ValueError("业务对象标识无效")
    expected = {key.strip() for key in args.expect_property}
    if "" in expected:
        raise ValueError("预期属性名不能为空")
    row = integration_entity(args.system, args.form)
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
        raise ValueError("目标系统连接下未找到该实体集成对象")
    if args.mode == "sync-entity" or (
        args.mode == "ensure-entity" and (not row["properties"] or str(row["initialized"]) != "1")
    ):
        original_id = row["id"]
        invoke("integration-object-sync-entity", args.timeout, context=row)
        row = integration_entity(args.system, args.form)
        if not row or row["id"] != original_id:
            raise ValueError("刷新后集成对象身份发生变化，请复核同一连接和实体")
    verified = bool(row and row["properties"] and str(row["initialized"]) == "1")
    missing = expected
    if row and expected:
        with cursor(route_database("eip")) as query:
            query.execute("SELECT fname FROM public.t_isc_dataproperty WHERE fid = %s AND fname = ANY(%s)",
                          (row["id"], sorted(expected)))
            missing = expected - {item["fname"] for item in query}
        verified = verified and not missing
    print(json.dumps({"step": "integration-entity-readback", "system": args.system,
                      "verified": verified, "missingProperties": sorted(missing), **(row or {})}, ensure_ascii=False))
    return 0 if verified else 1
