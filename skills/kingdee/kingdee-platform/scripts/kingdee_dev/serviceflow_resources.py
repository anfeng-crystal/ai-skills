"""Add and read named resources on an existing DEV service flow."""
import json
from pathlib import Path
import re

from database import route_database, cursor, runtime_entity
from resources import service_flow
from runner import invoke


RESOURCE_EDITS = {"resource-add", "resource-insert", "resource-update", "resource-delete"}


def add_flow_resource_commands(modes, handler):
    listing = modes.add_parser("resources", help="按流程编码回读有序的资源及实际引用")
    listing.add_argument("code")
    listing.set_defaults(handler=handler, timeout=60, verify_timeout=0)
    for mode, help_text in (
        ("resource-add", "在服务流程末尾追加资源"),
        ("resource-insert", "在指定资源前插入资源"),
        ("resource-update", "替换指定资源的类别、引用和别名"),
        ("resource-delete", "删除按别名指定的资源分录"),
    ):
        parser = modes.add_parser(mode, help=help_text)
        parser.add_argument("code")
        if mode != "resource-delete":
            parser.add_argument("--resources", type=Path, required=True,
                                help="有序 JSON 数组，每行提供 category、code 和 alias")
        if mode == "resource-insert":
            parser.add_argument("--before", dest="aliases", required=True, help="插入位置的已有别名")
        if mode in {"resource-update", "resource-delete"}:
            strategy = "append" if mode == "resource-delete" else "store"
            parser.add_argument("--alias", dest="aliases", action=strategy, required=True, help="现有资源别名")
        parser.add_argument("--timeout", type=int, default=95)
        parser.set_defaults(handler=handler, verify_timeout=0)


def resource_categories():
    form = runtime_entity("isc_service_flow")
    grid = next(field["ItemType"] for field in form["Properties"] if field.get("Name") == "resources")
    category = next(field for field in grid["Properties"] if field.get("Name") == "res_category")
    return {item["Value"] for item in category["ComboItems"]}


def resolve_resources(path, existing):
    from psycopg2 import sql

    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("服务流程资源需要非空 JSON 数组")
    categories = resource_categories()
    aliases = {item["falias"] for item in existing}
    identities = {(item["fcategory"], str(item["fresouce"])) for item in existing}
    references = []
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != {"category", "code", "alias"}
                or any(not isinstance(value, str) for value in row.values())):
            raise ValueError("每条服务流程资源需要 category、code 和 alias")
        category, code, alias = row["category"], row["code"], row["alias"]
        if category not in categories or not code.strip() or code != code.strip():
            raise ValueError("资源类别或引用编码无效")
        if not re.fullmatch(r"[A-Za-z0-9_]{1,50}", alias) or alias in aliases:
            raise ValueError("资源别名须唯一，且由 1 至 50 个字母、数字或下划线组成")
        aliases.add(alias)
        entity = runtime_entity(category)
        route = entity.get("DBRouteKey")
        table = entity.get("Alias")
        if not route or not isinstance(table, str) or not table:
            raise ValueError(f"DEV 无法定位资源类别：{category}")
        with cursor(route_database(route)) as query:
            query.execute(sql.SQL("SELECT fid::text AS id FROM {} WHERE fnumber = %s LIMIT 2").format(
                sql.Identifier("public", table)), (code,))
            matches = query.fetchall()
        if len(matches) != 1:
            raise ValueError(f"DEV 资源编码没有唯一匹配：{category}/{code}")
        reference_id = matches[0]["id"]
        if (category, reference_id) in identities:
            raise ValueError(f"流程已引用相同资源：{category}/{code}")
        identities.add((category, reference_id))
        references.append({"category": category, "code": code, "id": reference_id, "alias": alias})
    return references


def list_flow_resources(args, flow, snapshot):
    _, _, resources, _ = snapshot(flow["fid"])
    return emit_resources(args.code, resources)


def emit_resources(code, resources):
    print(json.dumps({"step": "service-flow-resources", "code": code, "rows": [
        {"category": item["fcategory"], "alias": item["falias"], "id": str(item["fresouce"]),
         "sourceId": str(item["fsource"]), "source": item["fres_source_text"].strip()}
        for item in resources
    ]}, ensure_ascii=False), flush=True)
    return 0


def edit_flow_resources(args, flow, snapshot):
    properties, variables, resources, topology = snapshot(flow["fid"])
    context, expected = resource_changes(args, resources)
    invoke("service-flow-resource-edit", args.timeout, context={
        "code": args.code, "id": str(flow["fid"]), "existing": [entry["falias"] for entry in resources], **context,
    })
    current = service_flow(args.code)
    after_properties, after_variables, after_resources, after_topology = snapshot(current["fid"])
    actual = {entry["falias"]: entry for entry in after_resources}
    unchanged = (entry for entry in resources if entry["falias"] not in context["replaced"])
    if (list(map(resource_identity, after_resources)) != expected or any(
            actual.get(entry["falias"]) != entry for entry in unchanged)
            or (after_properties, after_variables, after_topology) != (properties, variables, topology)
            or any(current[key] != flow[key] for key in flow.keys() - {"resources"})):
        raise ValueError("DEV 服务流程资源回读不一致")
    return emit_resources(args.code, after_resources)


def resource_identity(row):
    return row["fcategory"], row["falias"], str(row["fresouce"])


def resource_changes(args, existing):
    aliases = getattr(args, "aliases", [])
    if isinstance(aliases, str):
        aliases = [aliases]
    if len(set(aliases)) != len(aliases) or (
            args.mode in {"resource-insert", "resource-update"} and len(aliases) != 1):
        raise ValueError("请输入唯一的现有资源别名")
    resolved_rows = [i for i, entry in enumerate(existing) if entry["falias"] in aliases]
    if len(resolved_rows) != len(aliases):
        raise ValueError("DEV 资源别名没有唯一匹配")
    replace = args.mode in {"resource-update", "resource-delete"}
    affected = set(resolved_rows) if replace else set()
    preserved = [entry for i, entry in enumerate(existing) if i not in affected]
    changes = [] if args.mode == "resource-delete" else resolve_resources(args.resources, preserved)
    if args.mode == "resource-update" and len(changes) != 1:
        raise ValueError("修改资源只接受一条资源配置")
    position = resolved_rows[0] if resolved_rows else len(existing)
    expected = list(map(resource_identity, preserved))
    expected[position:position] = [(item["category"], item["alias"], item["id"]) for item in changes]
    return {"operation": args.mode, "rows": resolved_rows, "position": position,
            "resources": changes, "replaced": [existing[i]["falias"] for i in affected]}, expected
