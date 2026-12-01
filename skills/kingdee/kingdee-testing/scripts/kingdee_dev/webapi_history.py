"""Read WebAPI registration history for a verified DEV resource."""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory

from database import route_database, cursor
from runner import export_integration_resource, invoke
from webapi_transfer import parse_webapi_dts


ENTITY = "isc_apic_webapi"
EXPORT_AND_AUDIT_FIELDS = {"$entityname", "$isref", "creator_id", "modifier", "modifier_id", "modifytime"}
SENSITIVE = re.compile(r"authorization|cookie|credential|password|passwd|secret|token|api[-_]?key|signature|script", re.I)
MISSING = object()


def add_api_history_commands(modes, handler, *, restore=True):
    if restore:
        command = modes.add_parser("history-restore", help="还原停用且未发布的 DEV 登记")
        command.add_argument("code")
        command.add_argument("version", type=int)
        command.add_argument("--replace", action="store_true", help="确认覆盖同内码的 DEV 登记")
        command.add_argument("--backup", type=Path, help="用新 DTS 文件保留覆盖前的原生配置")
        command.add_argument("--timeout", type=int, default=65)
        command.set_defaults(verify_timeout=0, handler=handler)
    history = modes.add_parser("history", help="回读指定 DEV API 登记的原生历史版本")
    history.add_argument("code")
    history.add_argument("--version", type=int, help="精确筛选版本号")
    history.add_argument("--operation", help="精确筛选原生操作编码，例如 save")
    history.add_argument("--limit", type=int, default=20)
    history.add_argument("--offset", type=int, default=0)
    history.add_argument("--timeout", type=int, default=65)
    history.set_defaults(verify_timeout=0, handler=handler)
    compare = modes.add_parser("history-compare", help="比较同一登记的两个历史版本")
    compare.add_argument("code")
    compare.add_argument("first", type=int)
    compare.add_argument("second", type=int)
    compare.add_argument("--changes", choices=("all", "added", "updated", "deleted"), default="all")
    compare.add_argument("--output", type=Path, help="将差异保存为新的 JSON 文件")
    compare.add_argument("--timeout", type=int, default=65)
    compare.set_defaults(verify_timeout=0, handler=handler)


def webapi_history(args, record, *, entity=ENTITY, prefix="webapi"):
    if not 1 <= args.limit <= 100 or args.offset < 0:
        raise ValueError("历史记录条数须在 1 至 100 之间，偏移量不能为负数")
    if args.version is not None and args.version < 1:
        raise ValueError("版本号须为正整数")
    invoke(prefix + "-history", args.timeout, context={"entity": entity, "code": record["code"], "id": record["id"]})
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, fres_number AS code, fres_name AS name,
                   fversion AS version, trim(foperate_key) AS operation, fcreated_time::text AS created
            FROM public.t_iscb_res_history
            WHERE fres_id = %s AND fres_type = %s
              AND (%s IS NULL OR fversion = %s) AND (%s IS NULL OR trim(foperate_key) = %s)
            ORDER BY fversion DESC, fid DESC LIMIT %s OFFSET %s
        """, (record["id"], entity, args.version, args.version, args.operation, args.operation, args.limit, args.offset))
        history = [dict(row) for row in query.fetchall()]
    print(json.dumps({"step": prefix + "-history-readback", "code": record["code"], "versions": history}, ensure_ascii=False))
    return 0


def selected_versions(record, versions, entity=ENTITY):
    if min(versions) < 1 or len(set(versions)) != len(versions):
        raise ValueError("请选择不同的正整数版本号")
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, fversion AS version, fres_content_tag AS snapshot
            FROM public.t_iscb_res_history
            WHERE fres_id = %s AND fres_type = %s AND fres_number = %s AND fversion = ANY(%s)
            ORDER BY fversion
        """, (record["id"], entity, record["code"], versions))
        selected = [dict(row) for row in query]
    if [row["version"] for row in selected] != sorted(versions):
        raise ValueError("DEV 登记没有唯一匹配的指定历史版本")
    for row in selected:
        row["snapshot"] = json.loads(row["snapshot"])
        if row["snapshot"].get("id") != record["id"] or row["snapshot"].get("number") != record["code"]:
            raise ValueError("DEV 历史快照与当前登记不一致")
    return selected


def history_context(record, selected):
    return {"id": record["id"], "code": record["code"],
            "versions": [{key: row[key] for key in ("id", "version")} for row in selected]}


def definition(snapshot):
    return {key: value for key, value in snapshot.items() if key not in EXPORT_AND_AUDIT_FIELDS}


def export_definition(snapshot):
    result = definition(snapshot)
    # DTS serializes these two unused parameter-type fields as empty strings.
    for section, field in (("web_url_params", "url_param_type"), ("web_req_header", "req_h_param_type")):
        if section in result:
            result[section] = [dict(row, **{field: ""}) if field in row and row[field] is None else row
                               for row in result[section]]
    return result


def snapshot_fields(first, second, path=""):
    if isinstance(first, dict) and isinstance(second, dict):
        parameter_names = (value for fields in (first, second) for name, value in fields.items()
                           if name.endswith("_param_name") and isinstance(value, str))
        if all(not SENSITIVE.search(name) for name in parameter_names):
            for key in sorted(first.keys() | second.keys()):
                yield from snapshot_fields(first.get(key, MISSING), second.get(key, MISSING), f"{path}.{key}" if path else key)
            return
    if isinstance(first, list) and isinstance(second, list):
        if all(isinstance(row, dict) and isinstance(row.get("id"), str) for row in [*first, *second]):
            by_id = ({row["id"]: row for row in value} for value in (first, second))
            old, new = by_id
            if len(old) == len(first) and len(new) == len(second):
                if old.keys() == new.keys() and list(old) != list(new):
                    yield {"field": f"{path}.order", "change": "updated"}
                for key in dict.fromkeys([*old, *new]):
                    yield from snapshot_fields(old.get(key, MISSING), new.get(key, MISSING), f"{path}[{key}]")
                return
    if type(first) is type(second) and first == second:
        return
    status = "added" if first is MISSING else "deleted" if second is MISSING else "updated"
    change = {"field": path, "change": status}
    # Keep parameter text and script bodies out of the command output and reports.
    values = {label: value for label, value in (("before", first), ("after", second)) if value is not MISSING}
    if not SENSITIVE.search(path) and all(isinstance(value, (int, bool, type(None))) for value in values.values()):
        change.update(values)
    yield change


def fresh_output(path, suffix):
    path = path.absolute()
    if path.suffix.lower() != suffix or not path.parent.is_dir() or os.path.lexists(path):
        raise ValueError(f"请指定存在的目录和未占用的 {suffix} 文件名")
    return path


def compare_webapi_history(args, record, *, entity=ENTITY, prefix="webapi"):
    output = fresh_output(args.output, ".json") if args.output else None
    selected = selected_versions(record, [args.first, args.second], entity=entity)
    events = invoke(prefix + "-history-compare", args.timeout, context={**history_context(record, selected), "entity": entity})
    native = [event for event in events if event.get("step") == prefix + "-history-native-comparison"]
    if len(native) != 1:
        raise ValueError("DEV 未确认完成原生版本比较")
    first, second = (definition(row["snapshot"]) for row in selected)
    changes = [row for row in snapshot_fields(first, second) if args.changes in ("all", row["change"])]
    result = {"step": prefix + "-history-comparison", "code": record["code"],
              "versions": [row["version"] for row in selected], "changeFilter": args.changes,
              "nativeCounts": native[0]["counts"], "changedFields": changes}
    if output:
        with TemporaryDirectory(prefix="kingdee-webapi-history-", dir=output.parent) as directory:
            staged = Path(directory, "comparison.json")
            with os.fdopen(os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                json.dump(result, file, ensure_ascii=False, indent=2)
                file.write("\n")
            os.link(staged, output)
    print(json.dumps(result, ensure_ascii=False))
    return 0


def restore_webapi_history(args, record, *, entity=ENTITY, prefix="webapi"):
    if not args.replace:
        raise ValueError("还原会覆盖当前 DEV 配置，请显式传入 --replace")
    if record["enabled"] != "0" or not record["not_publish"]:
        raise ValueError("还原前请确认当前 DEV 登记已停用且未开放发布")
    selected = selected_versions(record, [args.version], entity=entity)
    snapshot = selected[0]["snapshot"]
    if snapshot.get("enable") != "0" or snapshot.get("not_publish") is not True or snapshot.get("is_publish") is not False:
        raise ValueError("请选择停用且未发布的历史版本")
    backup = fresh_output(args.backup, ".dts") if args.backup else None
    with TemporaryDirectory(prefix="kingdee-api-restore-") as directory:
        export = backup or Path(directory, "previous.dts")
        export_integration_resource(export, args.timeout, entity, record["id"], record["code"])
        previous = parse_webapi_dts(export.read_bytes(), record["code"], entity=entity)
        if (previous.get("id") != record["id"] or previous.get("enable") != "0"
                or previous.get("not_publish") is not True or previous.get("is_publish") is not False):
            raise ValueError("备份回读的登记内码或使用和开放状态已变动，请重新核对")
        try:
            events = invoke(prefix + "-history-restore", args.timeout,
                            context={**history_context(record, selected), "entity": entity})
            outcome = [event for event in events if event.get("step") == prefix + "-history-native-restore"]
            if len(outcome) != 1:
                raise ValueError("DEV 未确认历史还原结果，请先回读登记")
            after = Path(directory, "restored.dts")
            export_integration_resource(after, args.timeout, entity, record["id"], record["code"])
            actual = parse_webapi_dts(after.read_bytes(), record["code"], entity=entity)
            mismatched = list(snapshot_fields(export_definition(snapshot), definition(actual)))
            if mismatched:
                raise ValueError("DEV 还原回读有差异 " + "、".join(item["field"] for item in mismatched))
        except (ValueError, OSError) as error:
            if backup is None:
                with NamedTemporaryFile(prefix="kingdee-api-before-restore-", suffix=".dts", delete=False) as retained:
                    retained.write(export.read_bytes())
                    backup = Path(retained.name)
            raise ValueError(f"{error}。还原前 DTS 已保存在 {backup}") from error
    print(json.dumps({"step": prefix + "-history-restored", "code": record["code"], "id": record["id"],
                      "version": args.version, "backup": str(backup) if backup else None,
                      "unchanged": outcome[0]["unchanged"]}, ensure_ascii=False))
    return 0
