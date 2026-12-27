#!/usr/bin/env python3
"""Read-only inventory and comparison for Kingdee metadata ZIP packages."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET


XML_SUFFIXES = {".dym", ".dymx", ".xml"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stream_digest(stream) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def safe_member(name: str) -> bool:
    return not (
        name.startswith("/")
        or PureWindowsPath(name).drive
        or ".." in name.split("/")
        or "\\" in name
    )


def child_text(node: ET.Element, name: str) -> str | None:
    child = node.find(name)
    if child is None or child.text is None:
        return None
    value = child.text.strip()
    return value or None


def xml_summary(name: str, data: bytes) -> dict:
    result = {"entry": name, "sha256": sha256_bytes(data), "validXml": False}
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        result["parseError"] = str(exc)
        return result

    result["validXml"] = True
    result["designUnits"] = [
        {"kind": unit.tag, "number": child_text(unit, "Number"), "version": child_text(unit, "Version")}
        for unit in root.findall("./DesignMetas/*")
    ]
    result["classNames"] = sorted({n.text.strip() for n in root.iter("ClassName") if n.text and n.text.strip()})
    result["modelTypes"] = sorted(
        {text for node in root.iter("ModelType") if (text := (node.text or "").strip())}
    )
    result["numbers"] = sorted(
        {text for node in root.iter("Number") if (text := (node.text or "").strip())}
    )
    result["parentIds"] = sorted(
        {text for node in root.iter("ParentId") if (text := (node.text or "").strip())}
    )
    result["inheritPaths"] = sorted(
        {text for node in root.iter("InheritPath") if (text := (node.text or "").strip())}
    )

    actions = Counter()
    overrides = []
    for node in root.iter():
        action = node.attrib.get("action")
        if action:
            actions[action] += 1
        if action in {"edit", "reset", "delete"}:
            overrides.append(
                {
                    "tag": node.tag,
                    "action": action,
                    "oid": node.attrib.get("oid"),
                    "key": child_text(node, "Key"),
                    "name": child_text(node, "Name"),
                    "operationKey": child_text(node, "OperationKey"),
                }
            )
    result["actions"] = dict(sorted(actions.items()))
    result["overrides"] = overrides
    return result


def inspect_package(path: Path, raw: bytes | None = None) -> dict:
    if raw is None:
        raw = path.read_bytes()
    result = {
        "path": str(path),
        "sha256": sha256_bytes(raw),
        "size": len(raw),
        "validZip": False,
        "members": [],
        "unsafeMembers": [],
        "duplicateMembers": [],
        "xml": [],
    }
    try:
        # Hash, CRC-check and parse the same bytes, even if the input path changes.
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            counts = Counter(archive.namelist())
            result["duplicateMembers"] = sorted(name for name, count in counts.items() if count > 1)
            for info in archive.infolist():
                member = {
                    "name": info.filename,
                    "size": info.file_size,
                    "crc": f"{info.CRC:08x}",
                    "directory": info.is_dir(),
                }
                result["members"].append(member)
                if not safe_member(info.filename):
                    result["unsafeMembers"].append(info.filename)
                if info.is_dir():
                    continue
                with archive.open(info) as stream:
                    if Path(info.filename).suffix.lower() in XML_SUFFIXES:
                        summary = xml_summary(info.filename, stream.read())
                        result["xml"].append(summary)
                        member["sha256"] = summary["sha256"]
                    else:
                        member["sha256"] = stream_digest(stream)
            result["validZip"] = True
    except (zipfile.BadZipFile, RuntimeError, EOFError) as exc:
        if result["members"]:
            result["badMember"] = result["members"][-1]["name"]
        result["zipError"] = str(exc)
    return result


def member_hashes(path: Path, inventory: dict | None = None) -> dict[str, str]:
    info = inventory if inventory is not None else inspect_package(path)
    if not info["validZip"] or info["duplicateMembers"]:
        return {}
    return {entry["name"]: entry["sha256"] for entry in info["members"] if not entry["directory"]}


def valid(info: dict) -> bool:
    return (info["validZip"] and not info["unsafeMembers"] and not info["duplicateMembers"]
            and all(item["validXml"] for item in info["xml"]))


def compare_packages(before: Path, after: Path, strict_members: bool, require_identical=False) -> tuple[dict, int]:
    before_info = inspect_package(before)
    raw = after.read_bytes()
    identical = before_info["sha256"] == sha256_bytes(raw)
    after_info = dict(before_info, path=str(after)) if identical else inspect_package(after, raw)
    before_hashes = member_hashes(before, before_info)
    after_hashes = member_hashes(after, after_info)
    before_names = set(before_hashes)
    after_names = set(after_hashes)
    result = {
        "before": before_info,
        "after": after_info,
        "addedMembers": sorted(after_names - before_names),
        "removedMembers": sorted(before_names - after_names),
        "changedMembers": sorted(
            name for name in before_names & after_names if before_hashes[name] != after_hashes[name]
        ),
        "unchangedMembers": sorted(
            name for name in before_names & after_names if before_hashes[name] == after_hashes[name]
        ),
        "strictMembers": strict_members,
        "sameArchive": identical,
    }
    invalid = (not valid(before_info) or not valid(after_info)
               or (require_identical and not identical)
               or (strict_members and (result["addedMembers"] or result["removedMembers"])))
    return result, 2 if invalid else 0


def batch_files(root: Path) -> dict[str, Path]:
    files = {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            if path.is_symlink():
                raise ValueError("batch contains a symbolic link")
            if path.is_dir():
                pending.append(path)
            elif path.suffix.lower() == ".zip":
                if not path.is_file():
                    raise ValueError("expected a ZIP file")
                files[path.relative_to(root).as_posix()] = path
    return files


def zip_digest(path: Path) -> str:
    if not path.is_file() or path.resolve(strict=True) != path:
        raise ValueError("missing or redirected ZIP")
    with path.open("rb") as stream:
        if not zipfile.is_zipfile(stream):
            raise ValueError("invalid ZIP")
        stream.seek(0)
        return stream_digest(stream)


def verify_batch(before: Path, originals: Path, after: Path, restore: list[str]) -> tuple[dict, int]:
    """Compare whole archives by relative path. Never restore, unpack or rewrite a file."""
    roots = [p.resolve(strict=True) for p in (before, originals, after)]
    if len(set(roots)) != 3 or any(p in q.parents for p in roots for q in roots):
        raise ValueError("use three independent snapshot directories")
    before, originals, after = roots
    previous, actual = batch_files(before), batch_files(after)
    targets = set(restore)
    if not targets or len(targets) != len(restore) or not targets <= previous.keys():
        raise ValueError("restoration scope must contain distinct relative ZIP paths in the baseline")
    rows = []
    for key in sorted(previous.keys() | actual.keys()):
        source = originals / key if key in targets else previous.get(key)
        expected = zip_digest(source) if source else None
        found = zip_digest(actual[key]) if key in actual else None
        rows.append({"path": key, "restore": key in targets, "expectedSha256": expected,
                     "actualSha256": found, "match": expected == found})
    matched = all(row["match"] for row in rows)
    return {"sameAsExpected": matched, "archives": rows}, 0 if matched else 2


# These are template style IDs verified for each model. XML tags come from the template, not the style name.
_COMMON = ("FieldAp EntryFieldAp EntryAp EntryFieldContainerAp OperationColumnAp CardEntryAp CardEntryField "
           "Button Label Hyperlink Image AttachmentPanel FlexPanel Tab TabPage FieldgroupPanel")
_PC = _COMMON + " EntryFieldGroupAp FlatFieldAp FloatButton BarItem Toolbar FieldsetPanel BillList ListColumn"
_MOBILE = _COMMON + " MToolbar MBarItem MTabBar MTabBarItem MTabBarForm"
_STYLES = {
    "DynamicFormModel": _PC + " Form", "BillFormModel": _PC + " BillForm", "BaseFormModel": _PC + " BasedataForm",
    "MobileFormModel": _MOBILE + " MobileForm", "MobileBillFormModel": _MOBILE + " MobileBillForm",
    "ReportFormModel": "EntryFieldAp EntryFieldGroupAp ReportListAp ReportForm Button",
    "BillListCardViewModel": "Button BarItem ListColumn_n Label", "MobileListModel": "MToolbar_n MBarItem_n",
}


def review_xml(archive, name):
    if archive.getinfo(name).file_size > 20 * 1024 * 1024:
        raise ValueError("oversized XML")
    data = archive.read(name)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("unexpected XML declaration")
    return ET.fromstring(data)


def model_options(jar, model):
    root = review_xml(jar, "DomainModelTypeDefiners.xml")
    defs = {n.findtext("TypeName"): n for n in root.findall("Definers/DomainModelTypeDefiner")}
    chain = []
    key = model
    while key:
        if key in chain or len(chain) >= 12:
            raise ValueError("invalid model inheritance")
        chain.append(key)
        key = defs[key].findtext("ParentTypeName")

    def styles(kind):
        layers = {}
        for key in reversed(chain):
            for ref in defs[key].findall(kind + "Resources/Resource/FileName"):
                name = ref.text or ""
                if name == "PropertyGroupType.xml":
                    continue
                if "/" in name or "\\" in name or not name.endswith(("Property.xml", "Template.xml")):
                    raise ValueError("unexpected SDK resource")
                for layer in review_xml(jar, name).findall("Style"):
                    layers.setdefault(layer.get("Id"), []).append((name, layer))
        return layers

    templates, properties = styles("Element"), styles("Property")
    names, editors = {}, {}
    for key, layers in properties.items():
        for file, node in layers:
            if node.findtext("PropertyName") in ("Lock", "Visible"):
                names[key] = node.findtext("PropertyName")
            if key and node.find("Editor") is not None:
                editors[key] = (file + "#" + key, node.find("Editor"))

    def ancestors(key, seen):
        if key in seen:
            return
        seen.add(key)
        for _, node in templates.get(key, []):
            for parent in node.get("style", "").split(","):
                if parent:
                    yield from ancestors(parent, seen)
        yield key

    rules = {}
    for key in _STYLES[model].split():
        tags = {s.findtext("Id") for _, s in templates.get(key, []) if s.findtext("Id")}
        if len(tags) != 1:
            continue
        tag = tags.pop()
        mapped = {}
        for parent in ancestors(key, set()):
            for file, node in properties.get(parent, []):
                for prop in node.findall("Properties/Property"):
                    ref, name = prop.get("style"), prop.get("oid")
                    if ref in names:
                        mapped[names[ref]] = editors.get(ref)
                    elif name in ("Lock", "Visible"):
                        if prop.get("action") == "remove":
                            mapped.pop(name, None)
                        elif prop.get("action") == "edit" and name in mapped and prop.find("Editor") is not None:
                            mapped[name] = (file + "#" + parent + "." + name, prop.find("Editor"))
        for name, rule in mapped.items():
            if rule:
                source, node = rule
                editor = json.loads((node.text or "") + "".join(c.tail or "" for c in node))
                if isinstance(editor, dict) and editor.get("type") == "mcombo" and editor.get("items"):
                    values = [item["id"] for item in editor["items"]]
                    if all(isinstance(v, str) for v in values):
                        rules[tag, name] = {"source": source, "options": values}
    return rules


def page_scope(member, design, form):
    model = child_text(design, "ModelType") or child_text(form, "ModelType")
    page = {"member": member, "number": child_text(design, "Number") or child_text(form, "Key"),
            "id": child_text(design, "Id") or child_text(form, "Id"), "modelType": model,
            "controlCount": 0, "controlTypes": Counter(), "states": [],
            "review": dict.fromkeys(("UI", "interaction", "style", "logic"), "not-verified-online")}

    def visit(node, current):
        # Nested list and mobile designs need their own evidence. Never borrow the enclosing page's editor.
        tag = node.tag
        if node is not form and (tag.endswith(("Meta", "Metadata"))
                                 or (tag == "ListFormAp" and current != "BillListCardViewModel")
                                 or (tag.startswith("Mobile") and not (current or "").startswith("Mobile"))):
            current = None
        current = child_text(node, "ModelType") or current
        if tag.endswith("Ap"):
            page["controlCount"] += 1
            page["controlTypes"][tag] += 1
        index = page["controlCount"]
        for child in node:
            if child.tag in ("Lock", "Visible"):
                page["states"].append({"control": tag, "key": child_text(node, "Key"), "oid": node.get("oid"),
                                       "id": child_text(node, "Id"), "index": index,
                                       "modelType": current, "property": child.tag, "value": child.text or ""})
            else:
                visit(child, current)

    visit(form, model)
    return page


def review_page(path, sdk_jar=None):
    pages = []
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if (len(entries) != len(set(archive.namelist())) or sum(i.file_size for i in entries) > 50 * 1024 * 1024
                    or any(not safe_member(i.filename) or ".." in i.filename.split("/") for i in entries)):
                raise ValueError("unsafe or oversized page package")
            for info in entries:
                if info.is_dir() or Path(info.filename).suffix.lower() not in {".dym", ".xml"}:
                    continue
                root = review_xml(archive, info.filename)
                if root.tag == "FormMetadata":
                    pages.append(page_scope(info.filename, root, root))
                for design in [root] if root.tag == "DesignFormMeta" else root.findall("./DesignMetas/DesignFormMeta"):
                    for form in design.findall("DataXml/FormMetadata"):
                        pages.append(page_scope(info.filename, design, form))
        if not pages:
            raise ValueError("no page design")
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, ET.ParseError, EOFError):
        return {"error": "invalid page package or missing form metadata"}, 2

    rules = {}
    sdk = "not-provided"
    states = [item for page in pages for item in page["states"]]
    if sdk_jar:
        try:
            with zipfile.ZipFile(sdk_jar) as jar:
                if len(jar.infolist()) != len(set(jar.namelist())):
                    raise zipfile.BadZipFile("ambiguous SDK resources")
                sdk = "opened"
                for model in {s["modelType"] for s in states} & _STYLES.keys():
                    try:
                        rules[model] = model_options(jar, model)
                    except (KeyError, TypeError, ValueError, ET.ParseError, RuntimeError):
                        sdk = "incomplete"
        except (OSError, zipfile.BadZipFile, EOFError):
            sdk = "unreadable"
    for item in states:
        rule = rules.get(item["modelType"], {}).get((item["control"], item["property"]))
        values = [v for v in item["value"].split(",") if v]
        if item["control"] in ("FieldAp", "EntryFieldAp"):
            item["fieldBinding"] = "needs-review"
        if rule and values:
            bad = [v for v in values if v not in rule["options"]]
            item.update(rule, status="unlisted-option" if bad else "listed-by-editor", unlisted=bad)
        else:
            item.update(status="needs-review", reason="no-confirmed-editor" if values else "empty-selection")
    invalid = sum(s["status"] == "unlisted-option" for s in states)
    return {"pages": pages, "sdk": sdk, "unlistedCount": invalid,
            "pendingCount": sum(s["status"] == "needs-review" for s in states)}, 2 if invalid else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect", help="Inspect one ZIP without extracting it")
    inspect_parser.add_argument("package", type=Path)
    review = subparsers.add_parser("review-page", help="Review page scope and native state options offline")
    review.add_argument("package", type=Path)
    review.add_argument("--sdk-jar", type=Path, help="Local bos-metadata JAR for the target version")
    group = subparsers.add_parser("review-group", help="Check entity, base form and direct PC layouts together")
    group.add_argument("base", type=Path, help="Candidate ZIP with one entity and its base form")
    group.add_argument("--layout", action="append", type=Path, default=[], help="Candidate PC layout ZIP (repeatable)")
    group.add_argument("--template", action="append", type=Path, default=[],
                       help="Same-version ancestor XML or ZIP, one per option")
    group.add_argument("--previous-base", type=Path, help="Existing base ZIP in the target environment")
    group.add_argument("--previous-layout", action="append", type=Path, default=[],
                       help="Existing layout ZIP, matched to candidate by form ID (repeatable)")
    group.add_argument("--all-fields", action="store_true", help="Require designer-accessible controls for every field")
    storage = subparsers.add_parser("review-storage", help="Check entity and field removals against offline catalog evidence")
    storage.add_argument("before", type=Path, help="Original entity ZIP, DYM or XML")
    change = storage.add_mutually_exclusive_group(required=True)
    change.add_argument("--candidate", type=Path, help="Candidate for the same entity or layout")
    change.add_argument("--retire", metavar="ENTITY_ID", help="Explicitly retire the original entity")
    storage.add_argument("--mapping", type=Path, help="Pre-change physical mapping JSON")
    storage.add_argument("--readback", type=Path, help="Post-change platform and catalog readback JSON")
    compare_parser = subparsers.add_parser("compare", help="Compare two ZIPs without modifying them")
    compare_parser.add_argument("before", type=Path)
    compare_parser.add_argument("after", type=Path)
    compare_parser.add_argument("--strict-members", action="store_true")
    compare_parser.add_argument("--require-identical", action="store_true", help="Require the same whole ZIP digest")
    batch = subparsers.add_parser("verify-batch", help="Read-only check of a partial restoration and all other ZIPs")
    batch.add_argument("before", type=Path, help="Pre-restoration snapshot of the batch")
    batch.add_argument("originals", type=Path, help="Trusted original ZIPs at matching relative paths")
    batch.add_argument("after", type=Path, help="Readback snapshot of the batch")
    batch.add_argument("--restore", action="append", required=True, help="Restored ZIP path relative to the batch, repeatable")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "review-storage":
            from metadata_storage import review_storage
            result, code = review_storage(args, safe_member, review_xml)
        elif args.command == "review-group":
            from metadata_group import review_group
            result, code = review_group(args, safe_member, review_xml)
        elif args.command == "review-page":
            result, code = review_page(args.package, args.sdk_jar)
        elif args.command == "inspect":
            result = inspect_package(args.package)
            code = 0 if valid(result) else 2
        elif args.command == "verify-batch":
            result, code = verify_batch(args.before, args.originals, args.after, args.restore)
        else:
            result, code = compare_packages(args.before, args.after, args.strict_members, args.require_identical)
    except (OSError, ValueError, RuntimeError) as exc:
        result = {"error": str(exc) if isinstance(exc, ValueError) else "unreadable input or invalid snapshot"}
        code = 2
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
