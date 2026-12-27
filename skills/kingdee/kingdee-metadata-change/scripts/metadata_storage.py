"""Check native entity removals against independent, offline catalog evidence. Never execute DDL."""
from __future__ import annotations

import json
import zipfile
from xml.etree import ElementTree as ET

from metadata_group import load, text


def require(value, message):
    if not value:
        raise ValueError(message)


def label(value):
    return isinstance(value, str) and value and value.strip() == value


def strings(value):
    return isinstance(value, list) and all(label(x) for x in value) and len(value) == len(set(value))


def record(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(pairs) == len(obj), "duplicate JSON key")
        return obj

    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(isinstance(data, dict) and isinstance(data.get("objects"), list), "expected an objects array")
    for key in ("environment", "database", "entity"):
        require(label(data.get(key)), "missing " + key)
    return data


def entity(path, safe_member, review_xml):
    units = load(path, safe_member, review_xml)
    entities = [u for u in units if u.kind == "Entity"]
    require(len(entities) == 1 or len(units) == 1, "expected one entity or one layout")
    return entities[0] if entities else units[0]


def multilingual(tag):
    return tag.startswith(("MuliLang", "MultiLang", "MulLang"))


def inventory(unit):
    """Track local definitions by immutable ID. An inherited override is not a local field."""
    definitions, inherited = {}, {}
    for node in unit.items:
        if not (node.tag.endswith(("Field", "Entity")) or node.tag == "Column"):
            continue
        root = node.tag.endswith("Entity") and not node.tag.endswith("EntryEntity")
        owner = unit.id if root else node.get("oid") or text(node, "Id")
        require(label(owner) and (root or owner != unit.id) and owner not in definitions and owner not in inherited,
                "missing or ambiguous storage identity")
        require(not any(child.tag.endswith(("Field", "EntryEntity")) for child in node.iter() if child is not node),
                "nested storage definitions require separate mapping review")
        if not root and (node.get("oid") or node.get("action", "add") != "add"):
            inherited[owner] = ET.tostring(node, encoding="unicode").strip()
            continue
        storage_tags = [p.tag for p in node if p.tag.endswith(("FieldName", "TableName"))
                        or p.tag in {"ParentId", "dbRoute", "TableId", "IsPersist", "IsVirtual", "SplitTables"}]
        require(len(storage_tags) == len(set(storage_tags)), "ambiguous storage property")
        properties = {tag: text(node, tag) for tag in storage_tags}
        properties["tag"] = node.tag
        if node.find("SplitTables") is not None:
            properties["SplitTables"] = tuple(ET.tostring(t, encoding="unicode").strip()
                                              for t in node.find("SplitTables"))
        definitions[owner] = properties
    return definitions, inherited


def difference(args, safe_member, review_xml):
    before = entity(args.before, safe_member, review_xml)
    if args.candidate:
        after = entity(args.candidate, safe_member, review_xml)
        require((before.kind, before.id, before.parent, before.entity) ==
                (after.kind, after.id, after.parent, after.entity), "candidate identity or inheritance mismatch")
        if before.kind == "Form":
            return before.id, {}, {}, []
    else:
        require(before.kind == "Entity" and args.retire == before.id, "retirement requires the original entity ID")
    old, overrides = inventory(before)
    if args.candidate:
        new, current = inventory(after)
        require(overrides == current, "inherited changes require ancestor and effective mapping review")
        require((before.id in old) == (before.id in new), "root definition missing or changed")
        changed = sorted(k for k in old.keys() & new.keys() if old[k] != new[k])
        require(not changed, "storage or identity change requires migration review: " + ", ".join(changed))
    else:
        old.setdefault(before.id, {"tag": "Entity"})
        new = {}
    removed = {k: old[k] for k in sorted(old.keys() - new.keys())}
    require(not any(n.get("ParentId") in removed for n in new.values()), "surviving child of removed definition")
    for node in before.items:
        parent = text(node, "ParentId") or before.id
        if parent in removed and multilingual(node.tag) and node.get("action") not in {"delete", "remove"}:
            removed[parent]["language"] = True
    return before.id, removed, new, sorted(removed)


def physical_key(row):
    require(isinstance(row, dict) and all(label(row.get(k)) for k in ("schema", "table")),
            "expected an explicit schema and table")
    require("column" not in row or label(row["column"]), "empty column")
    return row["schema"], row["table"], row.get("column")


def indexed(rows):
    objects = {physical_key(row): row for row in rows}
    require(len(objects) == len(rows), "duplicate physical object")
    return objects


def field_names(node):
    return {v.casefold() for k, v in node.items() if k.endswith("FieldName") and v}


def mapped_objects(mapping, removed, kept, entity_id):
    require(mapping["entity"] == entity_id and label(mapping.get("reference")), "missing or wrong mapping source")
    objects = indexed(mapping["objects"])
    virtual = mapping.get("nonStored", [])
    require(strings(virtual) and set(virtual) <= removed.keys(), "invalid nonStored list")
    owners = {item.get("owner") for item in objects.values() if label(item.get("owner"))}
    require(not owners.intersection(virtual), "contradictory storage mapping")
    definitions = {**removed, **kept}
    retained_tables = {r["owner"] for r in objects.values() if "column" not in r and r.get("retain")
                       and label(r.get("owner"))}
    for owner, node in removed.items():
        if owner in virtual:
            require(not field_names(node) and not any(node.get(k) for k in
                    ("TableName", "GroupTableName", "SplitTables", "language")),
                    "nonStored conflicts with explicit storage")
            continue
        is_table = node["tag"].endswith("Entity")
        parent = node.get("ParentId") or entity_id
        # Only dropping the containing table accounts for its columns.
        if not is_table and parent in removed and parent not in retained_tables and owner not in owners:
            if parent not in virtual or not field_names(node):
                continue
        records = [k for k, r in objects.items() if r.get("owner") == owner]
        require(records, "missing physical mapping for " + owner)
        if is_table:
            role = "main" if owner == entity_id else "entry"
            primary = [t for s, t, c in records if not c and objects[s, t, c].get("role") == role]
            require(len(primary) == 1, "missing or ambiguous " + role + " table for " + owner)
            if node.get("TableName"):
                require(primary[0].casefold() == node["TableName"].casefold(), "table conflicts with original XML")
            auxiliaries = [k[1].casefold() for k in records if objects[k].get("role") == "auxiliary"]
            require(len(auxiliaries) >= len(node.get("SplitTables", ())), "missing split table")
            if node.get("GroupTableName"):
                require(node["GroupTableName"].casefold() in auxiliaries, "missing group table")
            if node.get("language"):
                require(any(objects[k].get("role") == "language" for k in records), "missing language table")
        else:
            container = definitions.get(parent, {})
            table = node.get("TableName") or container.get("TableName")
            columns = set()
            for k in records:
                if k[2] is None:
                    continue
                if multilingual(node["tag"]):
                    require(objects[k].get("role") == "language" and
                            (not table or k[1].casefold() != table.casefold()), "missing language column mapping")
                elif table:
                    require(k[1].casefold() == table.casefold(), "column on a different table")
                columns.add(k[2].casefold())
            require(field_names(node) <= columns, "incomplete or conflicting column mapping")
    for (schema, table, column), row in objects.items():
        owner = row.get("owner")
        require(label(owner) and owner in removed, "mapping outside removed definitions")
        retain = row.get("retain")
        require("retain" not in row or label(retain), "missing retention reason")
        if column:
            require(not removed[owner]["tag"].endswith("Entity"), "column requires a field owner")
            if not retain:
                require(not any(column.casefold() in field_names(n) for n in kept.values()),
                        "surviving field may reuse column, verify ownership")
        else:
            role = row.get("role")
            allowed = {"language", "auxiliary"}
            if removed[owner]["tag"].endswith("Entity"):
                allowed.add("main" if owner == entity_id else "entry")
            require(label(role) and role in allowed, "wrong physical table role")
            if not retain:
                require(not any(table.casefold() == n.get("TableName", "").casefold() for n in kept.values()),
                        "surviving definition may reuse table")
    return objects


def verify(mapping, objects, readback, removed, retiring):
    require(all(mapping[k] == readback[k] for k in ("environment", "database", "entity")),
            "readback scope mismatch")
    platform = readback.get("platform")
    require(isinstance(platform, dict) and label(platform.get("reference"))
            and platform.get("entityPresent") is (not retiring)
            and strings(platform.get("absent"))
            and set(platform["absent"]) == (set() if retiring else set(removed)), "platform removal not confirmed")
    require(label(readback.get("catalog")) and readback["catalog"] != platform["reference"],
            "missing independent catalog evidence")
    actual = indexed(readback["objects"])
    require(objects.keys() == actual.keys(), "catalog readback must cover exactly the mapped objects")
    issues = []
    for key, expected in objects.items():
        row = actual[key]
        require(strings(row.get("dependencies")) and strings(row.get("consumers")),
                "missing dependency or consumer check")
        require(isinstance(row.get("exists"), bool), "unknown object existence")
        if key[2] and row.get("tableExists") is not True:
            reason = "parent-table-not-confirmed"
        elif expected.get("retain"):
            reason = None if row["exists"] and row["consumers"] else "retention-unverified"
        elif row["dependencies"] or row["consumers"]:
            reason = "dependency-or-consumer"
        else:
            reason = "residual" if row["exists"] else None
        if reason:
            issues.append({"object": list(filter(None, key)), "reason": reason})
    return issues


def review_storage(args, safe_member, review_xml):
    report = {"status": "incomplete"}
    try:
        entity_id, removed, kept, ids = difference(args, safe_member, review_xml)
        report.update(entity=entity_id, removed=ids)
        if not removed:
            require(not args.mapping and not args.readback, "unexpected evidence without a removal")
            return {**report, "status": "no-local-removal"}, 0
        require(args.mapping, "original storage mapping required")
        mapping = record(args.mapping)
        objects = mapped_objects(mapping, removed, kept, entity_id)
        report.update(objects=mapping["objects"], nonStored=mapping.get("nonStored", []))
        if not args.readback:
            return {**report, "status": "awaiting-readback"}, 2
        issues = verify(mapping, objects, record(args.readback), ids, bool(args.retire))
        return {**report, "status": "incomplete" if issues else "verified", "issues": issues}, 2 if issues else 0
    except (ValueError, OSError, RuntimeError, ET.ParseError, zipfile.BadZipFile, EOFError) as exc:
        return {**report, "error": str(exc)}, 2
