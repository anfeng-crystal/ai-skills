"""Read-only binding checks for one Kingdee PC base form and its direct layouts."""
from __future__ import annotations

import base64
import itertools
import io
import json
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET


EDITORS = {"FieldAp", "EntryFieldAp"}
ROOTS = {"BaseEntity", "BillEntity", "FormAp", "BasedataFormAp", "BillFormAp"}
STYLES = {"CustomeStyles", "CustomStyles", "Style", "Css", "CSS"}
HIDE = re.compile(r"(?:^|[;{])\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)|"
                  r"opacity\s*:\s*0(?:\.0+)?)(?:\s*!important)?\s*(?:[;}]|$)", re.I)


@dataclass
class Layer:
    kind: str
    id: str
    parent: str
    entity: str
    items: ET.Element


def text(node, tag):
    return (node.findtext(tag) or "").strip()


def layers(root):
    # Read only design units. A nested mobile FormMetadata is not another base form.
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    units = root.findall("DesignMetas/*") if root.tag == "DeployMetadata" else [root]
    for unit in units:
        for kind in ("Form", "Entity"):
            if unit.tag == kind + "Metadata":
                design = unit
            elif unit.tag == "Design" + kind + "Meta":
                designs = unit.findall("DataXml/" + kind + "Metadata")
                if len(designs) != 1:
                    raise ValueError("ambiguous design unit")
                design = designs[0]
            else:
                continue

            def header(prop):
                values = {text(x, prop) for x in (unit, design)} - {""}
                if len(values) > 1:
                    raise ValueError("conflicting " + prop)
                return next(iter(values), "")

            identity = header("Id")
            parent = header("ParentId") or header("InheritPath").split(",")[-1].strip()
            if not identity or len(design.findall("Items")) != 1:
                raise ValueError("missing design identity or Items")
            yield Layer(kind, identity, parent, header("EntityId"), design.find("Items"))


def load(path, safe_member, review_xml, *, raw=None):
    if path.suffix.lower() in (".xml", ".dym"):
        if (len(raw) if raw is not None else path.stat().st_size) > 20 * 1024 * 1024:
            raise ValueError("oversized template")
        if raw is None:
            raw = path.read_bytes()
        if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            raise ValueError("unexpected XML declaration")
        units = list(layers(ET.fromstring(raw)))
    else:
        with zipfile.ZipFile(io.BytesIO(raw) if raw is not None else path) as z:
            entries = z.infolist()
            if (len(entries) != len(set(z.namelist())) or sum(i.file_size for i in entries) > 50 * 1024 * 1024
                    or any(not safe_member(i.filename) or ".." in i.filename.split("/") for i in entries)):
                raise ValueError("unsafe or oversized package")
            units = [u for i in entries if Path(i.filename).suffix.lower() in {".dym", ".xml"}
                     for u in layers(review_xml(z, i.filename))]
    if not units:
        raise ValueError("no design units")
    return units


def ancestry(unit, templates):
    chain = [unit]
    while unit.parent:
        parent = templates.get((unit.kind, unit.parent))
        if not parent or any(p.id == parent.id for p in chain):
            raise ValueError("unresolved or cyclic " + unit.kind + " ancestor " + unit.parent)
        chain.append(parent)
        unit = parent
    return reversed(chain)


def style_hidden(value):
    raw = value.strip()
    if not raw.startswith(("{", "[", "$")) and ":" not in raw:
        try:
            raw = base64.b64decode(raw, validate=True).decode()
        except (ValueError, UnicodeError):
            pass
    try:
        css = json.loads(raw)
    except ValueError:
        css = raw
    if isinstance(css, dict):
        css = css.get("content", ";".join(f"{k}:{v}" for k, v in css.items()))
    return bool(HIDE.search(str(css)))


def properties(node, prior):
    result = dict(prior)
    result["tag"] = node.tag
    for prop in node:
        if prop.get("action") in {"reset", "delete", "remove", "setnull"}:
            result.pop(prop.tag, None)
        elif prop.tag in STYLES:
            result[prop.tag] = "".join(prop.itertext()).strip()
        elif not len(prop):
            result[prop.tag] = (prop.text or "").strip()
    return result


def overlay(nodes, inherited, issue, *, derived=False, kind="Form", legacy_skips=None):
    result = inherited.copy()
    seen = set()
    for node in nodes:
        tag = node.tag
        if tag in ROOTS:
            # A native root oid can differ from the deployed design ID.
            if kind == "Form" and text(node, "Id"):
                result[text(node, "Id")] = properties(node, {})
            continue
        field = tag.endswith("Field")
        editor = tag in EDITORS
        column = tag.endswith("ListColumnAp") or node.find("ListFieldId") is not None
        if kind == "Entity" and not (field or tag.endswith("EntryEntity")):
            continue
        if kind == "Form" and field:
            issue("field-outside-entity", text(node, "Key"))
            continue
        action = node.get("action", "add")
        oid = node.get("oid", "")
        key = text(node, "Id")
        identity = oid if action != "add" else key
        relevant = field or editor or column or tag in {"EntryAp", "EntryEntity"}
        if relevant and identity in seen:
            issue("duplicate-delta", identity)
            continue
        seen.add(identity)
        if action == "add":
            # A legacy add of the same control/field identity is ignored by the SDK.
            # Keep this exception local to the new-base/old-layout transition.
            if (legacy_skips is not None and editor and key in inherited and not oid
                    and inherited[key]["tag"] == tag and text(node, "FieldId")
                    and inherited[key].get("FieldId") == text(node, "FieldId")):
                legacy_skips.append(key)
                continue
            if derived and editor:
                issue("independent-layout-editor", key or text(node, "Key"))
            if oid or not key or identity in result:
                if relevant or result.get(identity, {}).get("tag") in EDITORS:
                    issue("duplicate-or-invalid-id", identity or oid or tag)
                continue
            result[identity] = properties(node, {})
            continue
        if action not in {"edit", "remove", "delete", "reset"} or not oid or oid not in inherited:
            if relevant:
                issue("unresolved-override", oid or key or tag)
            continue
        prior = inherited[oid]
        if tag != prior["tag"] or (key and key != oid):
            issue("override-identity-mismatch", oid)
        elif action in {"delete", "remove"}:
            result.pop(oid, None)
        elif action == "reset":
            result[oid] = prior
        else:
            updated = properties(node, prior)
            if derived and editor and updated.get("FieldId") != prior.get("FieldId"):
                issue("layout-rebind", oid)
            result[oid] = updated
    return result


def form_layer(layer, controls, columns, issue, derived=False, legacy_skips=None):
    controls = overlay(layer.items, controls, issue, derived=derived, legacy_skips=legacy_skips)
    for collection in layer.items.findall("./*/ListMeta/FormMetadata/Items"):
        columns = overlay(collection, columns, issue)
    return controls, columns


def control_path(control, controls, issue, strict):
    path = []
    current = control
    while current:
        if current in path:
            issue("parent-cycle", control, current)
            break
        item = controls.get(current)
        if not item:
            issue("missing-parent", control, current)
            break
        path.append(current)
        if strict:
            for flag in ("Invisible", "Hidden"):
                if item.get(flag, "").lower() in {"true", "1"}:
                    issue("designer-hidden", control, current, flag)
            for prop in sorted(STYLES & item.keys()):
                if style_hidden(item[prop]):
                    issue("hidden-style", control, current, prop)
        current = item.get("ParentId")
    if strict and len(path) == 1 and not current:
        issue("missing-parent", control)
    return path


def check_page(fields, entries, controls, columns, issue, strict, required):
    bindings = defaultdict(list)
    keys = {f.get("Key") for f in fields.values()} - {None, ""}
    entry_keys = {n.get("Key"): i for i, n in entries.items()}
    runtime_empty = set()
    for cid, c in controls.items():
        if c["tag"] == "EntryAp" and c.get("EntryId", cid) not in entries:
            issue("missing-entry", cid, c.get("EntryId"))
        if c["tag"] not in EDITORS:
            continue
        fid = c.get("FieldId", "")
        if fid not in fields:
            issue("missing-field", cid, fid)
            continue
        bindings[fid].append(cid)
        path = control_path(cid, controls, issue, strict)
        runtime_empty.update(p for p in path if controls[p].get("Visible") == "")
        entry = fields[fid].get("ParentId")
        if c["tag"] == "EntryFieldAp" or entry in entries:
            grid = next((controls[p] for p in path[1:] if controls[p]["tag"] == "EntryAp"), {})
            if entry not in entries or grid.get("EntryId", grid.get("Id")) != entry or c["tag"] != "EntryFieldAp":
                issue("entry-mismatch", cid, entry)
    for fid, f in fields.items():
        if len(bindings[fid]) > 1:
            issue("duplicate-binding", fid, *bindings[fid])
        elif (strict or fid in required) and not bindings[fid]:
            issue("missing-editor", fid, f.get("Key"))
    for cid, c in itertools.chain(controls.items(), columns.items()):
        if "ListFieldId" not in c:
            continue
        ref = c["ListFieldId"]
        parts = ref.split(".")
        if parts[0] in entry_keys:
            valid = len(parts) > 1 and any(f.get("ParentId") == entry_keys[parts[0]]
                                          and f.get("Key") == parts[1] for f in fields.values())
        else:
            valid = parts[0] in keys or parts[0] in fields or ref in {"id", "fseq"}
        if not valid:
            issue("missing-list-field", cid, ref)
    summary = {"fieldCount": len(fields), "boundCount": sum(bool(v) for v in bindings.values()),
               "emptyRuntimeVisible": sorted(runtime_empty)}
    if strict:
        summary["fields"] = [{"fieldId": fid, "key": f.get("Key"), "controlIds": bindings[fid]}
                             for fid, f in fields.items()]
    return summary


def entity_nodes(entity, templates, issue):
    nodes = {}
    for layer in ancestry(entity, templates):
        nodes = overlay(layer.items, nodes, issue, kind="Entity")
    return nodes


def evaluate(base, layouts, templates, *, final=False, strict=False, previous=None, legacy=False):
    issues, pages = [], []
    entity, form = base
    page = form.id

    def issue(code, *refs):
        issues.append({"page": page, "code": code, "refs": refs})

    if (form.entity or form.id) != entity.id:
        issue("wrong-entity", form.entity or form.id, entity.id)
    nodes = entity_nodes(entity, templates, issue)
    controls, columns = {}, {}
    for layer in ancestry(form, templates):
        controls, columns = form_layer(layer, controls, columns, issue)
    fields = {i: n for i, n in nodes.items() if n["tag"].endswith("Field")}
    entries = {i: n for i, n in nodes.items() if n["tag"].endswith("EntryEntity")}
    required = fields.keys() - entity_nodes(previous, templates, issue).keys() if previous else set()
    seen = set()
    for fid, item in fields.items():
        key = (item.get("ParentId"), item.get("Key"))
        if not key[1] or key in seen:
            issue("invalid-field-key", fid, key[1])
        seen.add(key)
    if not fields:
        issue("no-fields")
    for layer in [form, *layouts]:
        page = layer.id
        skipped = []
        if layer is form:
            pc, listing = controls, columns
        else:
            if layer.id == form.id or layer.parent != form.id or (layer.entity and layer.entity != entity.id):
                issue("wrong-parent", layer.parent, layer.entity)
            pc, listing = form_layer(layer, controls, columns, issue, derived=final,
                                     legacy_skips=skipped if legacy else None)
        summary = check_page(fields, entries, pc, listing, issue, strict, required if layer is form else set())
        if skipped:
            summary["skippedLegacyAdds"] = skipped
        pages.append({"id": page, **summary})
    return {"ok": not issues, "issues": issues, "pages": pages}


def review_group(args, safe_member, review_xml):
    def read(path):
        return load(path, safe_member, review_xml)

    def pair(path):
        units = sorted(read(path), key=lambda layer: layer.kind)
        if [u.kind for u in units] != ["Entity", "Form"]:
            raise ValueError("expected one entity and one base form")
        return units

    def children(paths):
        result = []
        for path in paths:
            units = read(path)
            if len(units) != 1 or units[0].kind != "Form":
                raise ValueError("layout requires one form and no entity")
            result.extend(units)
        if len({u.id for u in result}) != len(result):
            raise ValueError("duplicate layout")
        return result

    try:
        templates = {}
        for path in args.template:
            for unit in read(path):
                if (unit.kind, unit.id) in templates:
                    raise ValueError("ambiguous template")
                templates[unit.kind, unit.id] = unit
        base, layouts = pair(args.base), children(args.layout)
        old = pair(args.previous_base) if args.previous_base else None
        previous = children(args.previous_layout)
        if old or previous:
            if not old or {x.id for x in previous} != {x.id for x in layouts}:
                raise ValueError("previous base and matching layout pairs required")
            if [x.id for x in old] != [x.id for x in base]:
                raise ValueError("previous and candidate IDs differ")
        final = evaluate(base, layouts, templates, final=True, strict=args.all_fields,
                         previous=old[0] if old else None)
        report = {"final": final, "oldBaseNewLayout": None, "newBaseOldLayout": None,
                  "importOrder": "not-checked" if final["ok"] else "blocked"}
        if previous:
            first = report["newBaseOldLayout"] = evaluate(base, previous, templates, legacy=True)
            second = report["oldBaseNewLayout"] = evaluate(old, layouts, templates)
            if final["ok"]:
                orders = {(True, True): "either", (True, False): "base-first",
                          (False, True): "layout-first", (False, False): "blocked"}
                report["importOrder"] = orders[first["ok"], second["ok"]]
        return report, 2 if report["importOrder"] == "blocked" else 0
    except (ValueError, OSError, RuntimeError, ET.ParseError, zipfile.BadZipFile, EOFError) as exc:
        return {"error": str(exc), "importOrder": "blocked"}, 2
