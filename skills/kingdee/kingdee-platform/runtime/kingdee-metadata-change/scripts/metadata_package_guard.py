#!/usr/bin/env python3
"""Read-only inventory and comparison for Kingdee metadata ZIP packages."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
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


def xml_summary(name: str, data: bytes, xml_details=None) -> dict:
    result = {"entry": name, "sha256": sha256_bytes(data), "validXml": False}
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        result["parseError"] = str(exc)
        return result

    result["validXml"] = True
    if xml_details:
        result.update(xml_details(root))
        return result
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


def inspect_package(path: Path, raw: bytes | None = None, *, xml_details=None) -> dict:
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
            if xml_details and sum(i.file_size for i in archive.infolist()) > 50 * 1024 * 1024:
                raise ValueError("oversized package")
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
                        summary = xml_summary(info.filename, stream.read(), xml_details)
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


# BOSExpression -> FormulaEngine -> excel.FunDef.initFunctions, Cosmic 7.0.
# Include the registered aliases. Editor entries with no RunClass are not registrations.
_BUILTINS = frozenset("""
YEAR MONTH DAY WEEK QUARTER ROUND ROUNDUP ROUNDDOWN IF TEXT T STR STRING LEFT RIGHT MID SUBSTR
SUBSTRING ABS REPT TRIM LOWER UPPER FIND CONCAT CONCATENATE SUBSTITUTE REPLACE DATEDIF DATEDIFF
DATEADD NOW TODAY LEN INT DATE TO_DATE TO_CHAR NUMBER VALUE JUDGE_STR_NULL EMPTY_TO_INT EMPTY_TO_NUMBER
EMPTY_TO_TEXT
""".split())
# BOS_CommonFunctionTypes.xml and BOS_BillFunctionTypes.xml with a bound RunClass.
_COMMON = frozenset("""
GETCURRUSERID GETSYSPARAM GETFIELDVALUE GETCONVERTTYPE ENABLEINDIRECTEXCHANGERATE EXCHANGERATEQUERY
NUMBERSTRING REMOVEZERO MULBASEDATAISNULL MULBASEDATANOTNULL MULBASEDATAINCLUDE MULBASEDATANOTINCLUDE
""".split())
_BILL = frozenset({"ISPUSH", "ISDRAW"})
_CONTEXTS = {"FormulaAction": "Expression", "ConditionValidation": "Expression", "BizRule": "PreCondition"}
_TOKEN = re.compile(r"""'(?:\\.|''|[^'\\])*'|"(?:\\.|""|[^"\\])*"|[^\W\d]\w*|\S""")
_LOGICAL = {"AND", "OR", "NOT", "IN"}


def function_calls(expression):
    tokens = list(_TOKEN.finditer(expression))
    for pos, token in enumerate(tokens[:-1]):
        name = token[0]
        if (tokens[pos + 1][0] != "(" or not name.isidentifier() or name.upper() in _LOGICAL
                or pos and tokens[pos - 1][0] == "."):
            continue
        field = tokens[pos + 2][0] if pos + 3 < len(tokens) and tokens[pos + 3][0] == ")" else None
        yield name, token.start() + 1, field


def review_registry(path, raw=None):
    if path is None:
        return {}
    data = json.loads(raw.decode("utf-8") if raw is not None else path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or not isinstance(data.get("source"), str) or not data["source"].strip()
            or data.get("engine") != "BOSExpression" or not isinstance(data.get("functions"), dict)):
        raise ValueError("提供目标版本 BOSExpression 注册依据 source 和分语境的 functions")
    registry = data["functions"]
    for context, names in registry.items():
        if (context not in _CONTEXTS or not isinstance(names, list)
                or not all(isinstance(n, str) and n.isidentifier() for n in names)):
            raise ValueError("注册函数须按 FormulaAction、ConditionValidation 或 BizRule 提供函数名称数组")
    return {key: {name.upper() for name in names} for key, names in registry.items()}


def rule_references(root, member):
    # A nested bill reference in a business rule is resolved against the runtime projection.
    for design in root.iter("DesignEntityMeta"):
        sources = {node.findtext("Key", "").lower() for node in design.iter("RefBillField")}
        if not sources:
            continue
        for rule in design.iter("BizRule"):
            tokens = list(_TOKEN.finditer(rule.findtext("PreCondition", "")))
            for i, token in enumerate(tokens):
                if token[0].lower() not in sources or (i and tokens[i - 1][0] == "."):
                    continue
                end = i
                while end + 2 < len(tokens) and tokens[end + 1][0] == "." and tokens[end + 2][0].isidentifier():
                    end += 2
                if end < i + 4:
                    continue
                yield {"member": member, "entity": design.findtext("Number"), "version": design.findtext("Version"),
                       "actionId": rule.findtext("Id") or rule.get("oid"), "column": token.start() + 1,
                       "path": ".".join(t[0] for t in tokens[i:end + 1:2]), "status": "needs-runtime-reference"}


def runtime_snapshots(paths, inputs=None):
    snapshots = {}
    for path in paths:
        data = json.loads(inputs[path] if inputs is not None else path.read_bytes())
        if not isinstance(data, dict) or not isinstance(data.get("Name"), str) or not data["Name"].strip():
            raise ValueError("运行实体缺少 Name")
        name = data["Name"].lower()
        if name in snapshots:
            raise ValueError("运行实体重复")
        if type(data.get("Version")) not in (str, int) or not isinstance(data.get("RefPropTypes"), list):
            raise ValueError("运行实体缺少 Version 或 RefPropTypes")
        fields = {}

        def collect(node):
            if isinstance(node, list):
                for item in node:
                    collect(item)
            elif isinstance(node, dict):
                if node.get("_Type_") == "RefBillProp":
                    key = str(node.get("Name") or "").lower()
                    if (not key or key in fields or not isinstance(node.get("BillEntityId"), str)
                            or not node["BillEntityId"].strip()):
                        raise ValueError("来源单引用字段缺失或重复")
                    fields[key] = node["BillEntityId"]
                for item in node.values():
                    collect(item)

        collect(data.get("Properties"))
        props = {}
        for item in data["RefPropTypes"]:
            if not isinstance(item, dict) or not isinstance(item.get("Id"), str) or not isinstance(item.get("Props"), str):
                raise ValueError("引用属性需给出 Id 与 Props")
            if item["Id"] in props:
                raise ValueError("引用对象重复")
            props[item["Id"]] = {p.strip().lower() for p in item["Props"].split(",")}
        snapshots[name] = (str(data["Version"]), fields, props, str(path))
    return snapshots


def check_runtime_references(reports, paths=(), *, snapshots=None):
    if snapshots is None:
        snapshots = runtime_snapshots(paths)
    for report in reports:
        for ref in report.get("referenceFindings", []):
            snapshot = snapshots.get((ref["entity"] or "").lower())
            if not snapshot:
                continue
            version, fields, props, source = snapshot
            ref.update(runtimeVersion=version, runtimeSource=source)
            field, suffix = ref["path"].lower().split(".", 1)
            if not ref["version"] or ref["version"] not in version.split("."):
                ref["status"] = "runtime-version-mismatch"
            elif suffix not in props.get(fields.get(field), ()):
                ref["status"] = "missing-runtime-reference"
                ref["missing"] = field if field not in fields else suffix
            else:
                ref["status"] = "projected"


def formula_review(member, root, registry, field_types):
    # Resolve local definitions first. The standard base template contributes a multilingual name.
    types = {node.findtext("Key", "").lower(): node.tag for node in root.iter()
             if node.tag.endswith("Field") and node.findtext("Key")}
    types.update(field_types)
    if root.find(".//BaseEntity") is not None and root.find(".//MuliLangTextField[@oid]") is not None:
        types.setdefault("name", "inherited-name")
    standard = _BUILTINS | _COMMON
    if root.find(".//BillEntity") is not None or root.tag == "BillEntity":
        standard |= _BILL
    for context, tag in _CONTEXTS.items():
        known = registry.get(context, standard)
        for index, node in enumerate(root.iter(context), 1):
            for expression in node.findall(tag):
                for name, column, field in function_calls(expression.text or ""):
                    item = {"member": member, "context": context, "action": index,
                            "actionId": node.findtext("Id") or node.get("oid"),
                            "column": column, "function": name}
                    if name.upper() not in known:
                        yield dict(item, status="needs-function-registration")
                    elif name.upper() == "TRIM" and field and types.get(field.lower()) in {
                            "MuliLangTextField", "MultiLangTextField", "inherited-name"}:
                        yield dict(item, field=field, status="needs-locale-review")


def numbering_validation_findings(member, root):
    for tag, field in (("BaseEntity", "number"), ("BillEntity", "billno")):
        blank = rf"""{field}\s*=\s*null\s+OR\s+TRIM\s*\(\s*{field}\s*\)\s*=\s*(?:""|'')"""
        for entity in root.iter(tag):
            code_number = entity.findtext("./BusinessControl/BusinessControl/CodeNumber") or ""
            if code_number.strip().lower() not in {"1", "true"}:
                continue
            for operation in entity.findall("./Operations/Operation"):
                for validation in operation.findall("./Validations/ConditionValidation"):
                    expression = (validation.findtext("Expression") or "").strip()
                    if re.fullmatch(blank, expression, flags=re.IGNORECASE):
                        yield {"member": member, "entity": entity.findtext("Key"), "operation": operation.get("oid"),
                               "field": field, "status": "needs-numbering-timing-check"}


def task_views(root, templates):
    """Inspect bindings and order across the four views, without inferring the rendered state."""
    from metadata_group import ancestry, layers, properties
    views = {}
    for form in layers(root):
        if form.kind != "Form":
            continue
        chain = list(ancestry(form, templates))
        for name, branch in (("pc", None), ("list", "ListMeta"), ("mobile", "MobMeta"), ("cards", "MobListMeta")):
            controls, aliases, unresolved = {}, {}, []
            for layer in chain:
                items = layer.items if not branch else layer.items.find(f"./*/{branch}/FormMetadata/Items")
                if items is None:
                    continue
                for node in items:
                    oid = node.get("oid")
                    key = aliases.get(oid, oid) if oid else node.findtext("Id")
                    if not key or oid and key not in controls:
                        unresolved.append(oid or node.tag)
                        continue
                    if node.get("action") in {"remove", "delete"}:
                        controls.pop(key, None)
                        continue
                    if node.findtext("PkId"):
                        aliases[node.findtext("PkId")] = key
                    controls[key] = properties(node, controls.get(key, {}))

            def order(item):
                index = item.get("Index", "0")
                return int(index) if index.isdecimal() and len(index) <= 9 else 0

            columns, groups, filters = [], [], {}
            for key, control in sorted(controls.items(), key=lambda item: order(item[1])):
                parent = control.get("ParentId")
                if control["tag"] in {"FieldsetPanelAp", "EntryFieldGroupAp", "LayoutFlexAp",
                                      "CardFlexPanelAp", "CardEntryFlexPanelAp", "AdvConAp"}:
                    groups.append({"id": key, **{k: control[k] for k in ("tag", "Name", "Index", "ParentId",
                        "Collapsible", "DefaultCollapse", "Direction", "Width", "Wrap", "Grow", "Shrink") if k in control}})
                if "FilterColumn" in control["tag"]:
                    filters.setdefault(parent or "", []).append(control.get("FieldName") or control.get("Key"))
                if not (control.get("FieldId") or control.get("ListFieldId")):
                    continue
                path = []
                while parent in controls and parent not in path:
                    path.append(parent)
                    parent = controls[parent].get("ParentId")
                if parent in path:
                    unresolved.append(key)
                columns.append({"parents": path, **{k: control[k] for k in ("Key", "Name", "FieldId", "ListFieldId",
                    "Index", "ParentId", "Visible", "Invisible", "Lock", "Width", "Summary", "NoDisplayScaleZero",
                    "AutoTextWrap", "Grow", "Shrink", "MobNoDisplayScaleZero", "DataType",
                    "DisplayFormatString", "ZeroShow", "Scale", "tag") if k in control}})
            if controls or unresolved:
                views[name] = {"groups": groups, "bindings": columns, "filters": filters, "unresolved": unresolved}
    return views


def quantity_settings(entity, views):
    editors = {}
    for view, config in views.items():
        for column in config["bindings"]:
            if column.get("FieldId"):
                editors.setdefault(column["FieldId"], {})[view] = {
                    k: column[k] for k in ("Summary", "NoDisplayScaleZero") if k in column}
    for node in entity.items:
        targets = node.findall("SummaryToField/SummaryToField")
        scope = node.findtext("DataScope")
        if not scope and not targets:
            continue
        detail = editors.get(node.findtext("Id"), {})
        totals = []
        for target in targets:
            linked = editors.get(target.findtext("FieldId"), {})
            differences = sorted(view for view in detail.keys() & linked.keys()
                                 if detail[view].get("NoDisplayScaleZero") != linked[view].get("NoDisplayScaleZero"))
            totals.append({"field": target.findtext("FieldKey"), "editors": linked,
                           "differentZeroDisplaySettings": differences})
        yield {"key": node.findtext("Key"), "scope": scope, "scale": node.findtext("Scale"),
               "checkRangeOnBlur": bool(scope), "editors": detail, "totals": totals}


def field_contracts(entity, views):
    """Expose the source and editor contract; only the requirement decides which inputs must be controlled."""
    by_id = {}
    for view, plan in views.items():
        for column in plan["bindings"]:
            if column.get("FieldId"):
                by_id.setdefault(column["FieldId"], []).append({"view": view, "key": column.get("Key"),
                    "lock": column.get("Lock"), "visible": column.get("Visible")})
    sources = {}
    for item in entity.items.findall(".//TakeBasePropertyAction/Expression/TakeValueId"):
        sources.setdefault(item.findtext("TargetField"), []).append(item.findtext("SrcField"))
    for node in entity.items:
        key = node.findtext("Key")
        if not key or not node.tag.endswith("Field"):
            continue
        values = [{"value": item.findtext("Value"), "caption": item.findtext("Caption")}
                  for item in node.findall("Items/ComboItem")]
        codes = [item["value"] for item in values]
        default = node.findtext("DefValue")
        contract = {"key": key, "type": node.tag, "column": node.findtext("FieldName"),
                    "hasDefault": default is not None, "takeFrom": sources.get(key, []),
                    "editors": by_id.get(node.findtext("Id"), [])}
        for tag in ("BaseEntityId", "BillEntityId", "EnumType", "Precision", "Scale", "MaxLength", "MustInput",
                    "EnableNull", "ZeroShow"):
            if node.findtext(tag):
                contract[tag] = node.findtext(tag)
        if values or node.tag == "ComboField":
            contract.update(options=values, checkValue=node.findtext("ComboValueCheck"),
                            uniqueValues=len(codes) == len(set(codes)),
                            defaultInOptions=default in codes if default is not None and codes else None)
        yield contract


def native_controls(root, templates, views):
    """Report design declarations and inherited actions. These do not prove actual grants."""
    from metadata_group import ancestry, entity_nodes, layers, properties
    for entity in layers(root):
        if entity.kind != "Entity":
            continue
        issues = []
        fields = entity_nodes(entity, templates, lambda *args: issues.append(list(args)))
        operations, control, dimension = {}, {}, {}
        for layer in ancestry(entity, templates):
            for node in layer.items:
                if node.tag not in {"BaseEntity", "BillEntity", "ReportEntity"}:
                    continue
                for element in node.findall("PermissionControl/PermissionControl"):
                    control = properties(element, control)
                for element in node.findall("PermissionDimension/PermissionDimension"):
                    dimension = properties(element, dimension)
                for operation in node.findall("Operations/Operation"):
                    oid = operation.get("oid")
                    key = oid or operation.findtext("Id")
                    if not key or oid and oid not in operations:
                        issues.append(["unresolved-operation", key])
                    elif operation.get("action") in {"delete", "remove"}:
                        operations.pop(key, None)
                    else:
                        operations[key] = properties(operation, operations.get(key, {}))
        yield {
            **({"fieldContracts": list(field_contracts(entity, views))} if views else {}),
            "quantitySettings": list(quantity_settings(entity, views)),
            "scriptDeclarations": Counter(name.rsplit("/", 1)[-1] for plugin in root.iter("Plugin")
                                          if (name := plugin.findtext("ClassName", "")).startswith("@")),
            "entity": entity.id, "parent": entity.parent, "issues": issues,
            "fieldTypes": {v["Key"]: v["tag"] for v in fields.values() if v.get("Key")},
            "functionControl": control.get("ControlFunction"), "dimension": dimension.get("DimensionControl"),
            "operationPermissions": {op["Key"]: op.get("PermissionItemId")
                                     for op in operations.values() if op.get("Key")},
            "businessRules": len(entity.items.findall(".//BizRule")),
            "formRules": len(root.findall(".//FormMetadata//Rules/*")),
            "validations": len(entity.items.findall(".//Validations/*")),
            "summaries": len(entity.items.findall(".//SummaryToField/SummaryToField")),
            "runtimePermissionsVerified": False,
        }


def review_page(path, sdk_jar=None, *, check_formulas=False, registry=None, templates=None, review_layout=False, raw=None):
    pages = []
    native = []
    layouts = []
    formula_findings = []
    reference_findings = []
    numbering_findings = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw) if raw is not None else path) as archive:
            entries = archive.infolist()
            if (len(entries) != len(set(archive.namelist())) or sum(i.file_size for i in entries) > 50 * 1024 * 1024
                    or any(not safe_member(i.filename) or ".." in i.filename.split("/") for i in entries)):
                raise ValueError("unsafe or oversized page package")
            for info in entries:
                extension = Path(info.filename).suffix.lower()
                if info.is_dir() or extension not in {".dym", ".xml", ".dymx"} or extension == ".dymx" and not check_formulas:
                    continue
                root = review_xml(archive, info.filename)
                if check_formulas:
                    types = {}
                    if templates and extension != ".dymx":
                        views = task_views(root, templates) if review_layout else {}
                        if review_layout:
                            layouts.append({"member": info.filename, "views": views, "renderVerified": False})
                        for controls in native_controls(root, templates, views):
                            native.append(controls)
                            types.update({k.lower(): v for k, v in controls["fieldTypes"].items()})
                    reference_findings.extend(rule_references(root, info.filename))
                    formula_findings.extend(formula_review(info.filename, root, registry or {}, types))
                    numbering_findings.extend(numbering_validation_findings(info.filename, root))
                if extension == ".dymx":
                    continue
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
    result = {"pages": pages, "sdk": sdk, "unlistedCount": invalid,
              "pendingCount": sum(s["status"] == "needs-review" for s in states)}
    if check_formulas:
        if review_layout:
            result["taskLayouts"] = layouts
        if templates:
            result["nativeControls"] = native
        result["formulaFindings"] = formula_findings
        if reference_findings:
            result["referenceFindings"] = reference_findings
        result["formulaAggregationFindings"] = [
            dict(item, status="needs-runtime-aggregation-check") for item in formula_findings
            if item["context"] == "FormulaAction" and item["function"].upper() == "SUM"]
        result["numberingValidationFindings"] = numbering_findings
    return result, 2 if invalid or formula_findings or reference_findings or numbering_findings else 0


def formula_templates(paths, snapshots=None):
    templates = {}
    if paths:
        from metadata_group import load
        for path in paths:
            for layer in load(path, safe_member, review_xml, raw=snapshots[path] if snapshots is not None else None):
                key = layer.kind, layer.id
                if key in templates:
                    raise ValueError("模板标识重复")
                templates[key] = layer
    return templates


def formula_package(path, registry, templates, review_layout, raw=None):
    result, _ = review_page(path, check_formulas=True, registry=registry, templates=templates,
                            review_layout=review_layout, raw=raw)
    return {key: result[key] for key in ("error", "formulaFindings", "referenceFindings", "numberingValidationFindings",
                                         "nativeControls", "taskLayouts") if key in result}


def formula_report(reports, registry):
    blocked = any(r.get("error") or any(f["status"] == "needs-function-registration"
                  for f in r.get("formulaFindings", [])) for r in reports)
    unresolved = any(view["unresolved"] for report in reports for layout in report.get("taskLayouts", [])
                     for view in layout["views"].values())
    refs_pending = any(ref["status"] != "projected" for r in reports for ref in r.get("referenceFindings", []))
    pending = blocked or unresolved or refs_pending or any(r.get("formulaFindings") or r.get("numberingValidationFindings") or
                             any(c["issues"] for c in r.get("nativeControls", [])) for r in reports)
    return {"engine": "BOSExpression", "registryContexts": sorted(registry),
            "packages": reports, "needsReview": pending, "blocked": blocked}, 2 if pending else 0


def review_formulas(packages, registry_path=None, template_paths=(), review_layout=False, runtime_entities=()):
    if review_layout and not template_paths:
        raise ValueError("布局核对需要同版祖先模板 --template")
    templates = formula_templates(template_paths)
    registry = review_registry(registry_path)
    reports = [{"package": path.name, **formula_package(path, registry, templates, review_layout)} for path in packages]
    if runtime_entities:
        check_runtime_references(reports, runtime_entities)
    return formula_report(reports, registry)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect", help="Inspect one ZIP without extracting it")
    inspect_parser.add_argument("package", type=Path)
    review = subparsers.add_parser("review-page", help="Review page scope and native state options offline")
    review.add_argument("package", type=Path)
    review.add_argument("--sdk-jar", type=Path, help="Local bos-metadata JAR for the target version")
    review.add_argument("--check-formulas", action="store_true", help="Review BOSExpression functions, locales and numbering")
    formulas = subparsers.add_parser("review-formulas", help="Review a batch of page ZIPs offline")
    formulas.add_argument("packages", type=Path, nargs="+")
    formulas.add_argument("--runtime-entity", type=Path, action="append", default=[],
                          help="Runtime entity JSON with Version, Properties and RefPropTypes (repeatable)")
    formulas.add_argument("--review-layout", action="store_true", help="Trace task views, list filters and totals")
    formulas.add_argument("--template", type=Path, action="append", default=[], help="Native template ZIP or DYM")
    for mode in (review, formulas):
        mode.add_argument("--function-registry", type=Path, help="Target BOSExpression registry JSON by context")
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
    from metadata_batch import add_review_batch
    add_review_batch(subparsers)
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
            result, code = review_page(args.package, args.sdk_jar,
                                      check_formulas=args.check_formulas or bool(args.function_registry),
                                      registry=review_registry(args.function_registry))
        elif args.command == "inspect-required":
            from metadata_batch import inspect_required
            result, code = inspect_required(args.packages, args.knowledge), 0
        elif args.command == "review-batch":
            from metadata_batch import review_batch
            result, code = review_batch(args)
        elif args.command == "review-formulas":
            result, code = review_formulas(args.packages, args.function_registry, args.template, args.review_layout,
                                           args.runtime_entity)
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
    json.dump(result, sys.stdout, ensure_ascii=False, indent=None if args.command == "inspect-required" else 2)
    sys.stdout.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
