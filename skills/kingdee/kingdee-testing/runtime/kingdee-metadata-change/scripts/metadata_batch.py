"""Offline metadata delta planning with task-local, successful check receipts."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

import metadata_package_guard as guard


SIZE_LIMIT = 50 * 1024 * 1024
DESIGN_TAGS = {"DesignFormMeta", "DesignEntityMeta", "FormMetadata", "EntityMetadata"}
REFERENCE_TAGS = {"ParentId", "InheritPath", "EntityId", "BaseEntityId", "BillEntityId", "FormId", "Form",
                  "FormNumber", "EntityNumber", "BaseEntityNumber", "BillEntityNumber"}


def add_review_batch(subparsers):
    inspect = subparsers.add_parser("inspect-required", help="Read local field, button and operation declarations without a candidate or report")
    inspect.add_argument("packages", type=Path, nargs="+")
    inspect.add_argument("--knowledge", help="Also show matching standard ancestors from @dev, @prod or a verified directory")
    batch = subparsers.add_parser("review-batch", help="Compare local metadata snapshots and review the affected ZIPs")
    batch.add_argument("before", type=Path)
    batch.add_argument("candidate", type=Path)
    batch.add_argument("--report", type=Path, required=True, help="Task-local details and reusable successful receipts")
    batch.add_argument("--template", type=Path, action="append", default=[], help="Native template ZIP or XML")
    batch.add_argument("--runtime-entity", type=Path, action="append", default=[],
                       help="Runtime entity JSON from the target (repeatable)")
    batch.add_argument("--function-registry", type=Path)
    batch.add_argument("--review-layout", action="store_true")
    batch.add_argument("--review-required", action="store_true", help="Compare field requirements, button checks and operation validations")
    batch.add_argument("--control-key", action="append", help="Compare local declarations for this exact control Key (repeatable)")
    batch.add_argument("--brief", action="store_true", help="Show object actions and the first discrepancies")
    batch.add_argument("--force", action="store_true", help="Repeat all local checks without using receipts")


def digest(value):
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    return guard.sha256_bytes(data)


def read_input(path):
    with path.open("rb") as stream:
        raw = stream.read(SIZE_LIMIT + 1)
    if len(raw) > SIZE_LIMIT:
        raise ValueError("oversized local input")
    return raw


def read_receipts(path, checker):
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        payload = envelope["payload"]
        if (envelope["sha256"] == digest(payload) and payload["checker"] == checker
                and all(isinstance(payload[k], dict) for k in ("inventory", "passed", "rows"))):
            return payload
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {"inventory": {}, "passed": {}, "rows": {}}


def write_report(path, payload):
    envelope = {"sha256": digest(payload), "payload": payload}
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(envelope, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def properties(node, fields):
    item = {k: node.get(k) for k in ("oid", "action") if k in node.attrib}
    for prop in node:
        name = prop.tag.rsplit("}", 1)[-1]
        if name in fields:
            value = (prop.text or "").strip()
            item[name] = {"action": prop.get("action"), "value": value} if prop.get("action") else value
    return item


def required_declarations(root):
    """Preserve the local operation and validation identities, including inherited edits without a Key."""
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "Operation":
            for validation in node.findall("{*}Validations/{*}MustInputValidation"):
                yield {"operation": properties(node, {"Key", "Name", "Id"}),
                       "validation": properties(validation, {"Id", "Enabled", "SkipMustInput"})}
        elif tag.endswith("Field") and any(node.find("{*}" + k) is not None for k in ("MustInput", "MustInputCondition")):
            yield {"field": properties(node, {"Key", "Id", "MustInput", "MustInputCondition"})}
        elif tag.endswith("Ap") and node.find("{*}CommitValidate") is not None:
            yield {"button": properties(node, {"Key", "Id", "OperationKey", "CommitValidate"})}


def snapshot_requirements(root):
    """Local declarations, including unnamed inherited overrides. Missing is not false."""
    designs = [root] if root.tag.rsplit("}", 1)[-1] in DESIGN_TAGS else root.findall("{*}DesignMetas/*")
    units = [{"kind": unit.tag.rsplit("}", 1)[-1],
              **properties(unit, {"Id", "Number", "Version", "ParentId", "InheritPath", "EntityId"})}
             for unit in designs if unit.tag.rsplit("}", 1)[-1] in DESIGN_TAGS]
    fields, buttons, operations = [], [], []
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag == "Operation":
            item = properties(node, {"Key", "Name", "Id", "OperationType"})
            checks = []
            for validation in node.findall("{*}Validations/{*}MustInputValidation"):
                rule = properties(validation, {"Id", "Enabled", "SkipMustInput", "PreCondition"})
                conditions = [c.text for c in validation.findall(".//{*}RuleCondition") if c.text]
                if conditions:
                    if rule.get("PreCondition") == "":
                        del rule["PreCondition"]
                    rule["conditions"] = conditions
                checks.append(rule)
            if item or checks:
                operations.append({**item, "localChecks": checks})
        elif tag.endswith("Field"):
            item = properties(node, {"Key", "Id", "MustInput", "MustInputCondition"})
            if "MustInput" in item or "MustInputCondition" in item:
                raw = item.get("MustInputCondition")
                if isinstance(raw, str) and raw.startswith("{"):
                    try:
                        parsed = json.loads(raw)
                    except ValueError:
                        parsed = None
                    if isinstance(parsed, dict) and parsed.get("RuleCondition"):
                        item["MustInputCondition"] = parsed["RuleCondition"]
                fields.append(item)
        elif tag.endswith("Ap"):
            item = properties(node, {"Key", "Id", "OperationKey", "CommitValidate", "Visible", "Invisible", "Text", "Name", "ShowStatus"})
            if "OperationKey" in item or "CommitValidate" in item or (tag == "BarItemAp" and item.get("oid")):
                buttons.append(item)
    return {"designs": units, "fields": fields, "buttons": buttons, "operations": operations}


def inspect_required(paths, knowledge=None):
    result = []
    ancestors = {}
    if knowledge:
        from metadata_author import Knowledge, expand_units
        from metadata_knowledge import ContractError, knowledge_path
        try:
            catalog = Knowledge(knowledge_path(knowledge))
        except ContractError as exc:
            raise ValueError(str(exc)) from exc

    def collect(root):
        if knowledge:
            for unit in expand_units(root, ""):
                for parent, record in catalog.resolve_standard_chain(unit):
                    key = (unit["kind"], record["fid"])
                    if key not in ancestors:
                        ancestors[key] = {"kind": key[0], "id": key[1], "number": record.get("fnumber"),
                                          "version": record.get("fversion"), **snapshot_requirements(parent)}
        return snapshot_requirements(root)

    for path in paths:
        data = guard.inspect_package(path, read_input(path), xml_details=collect)
        if not guard.valid(data):
            raise ValueError(f"invalid archive or XML: {path.name}")
        members = [item for item in data["xml"] if item["designs"]]
        if not members:
            raise ValueError(f"no form or entity design: {path.name}")
        result.append({"package": str(path), "sha256": data["sha256"], "members": members})
    output = {"packages": result}
    if knowledge:
        source = catalog.manifest["source"]
        output["knowledge"] = {"environment": catalog.environment, "capturedAt": source.get("snapshot_captured_at_utc"),
                               "ancestors": list(ancestors.values())}
    return output


def selected_controls(root, keys):
    """Keep all matches, including icons and duplicate keys in nested views. Do not infer runtime state."""
    views = {"ListMeta": "list", "MobMeta": "mobile", "MobListMeta": "cards"}
    fields = {"Id", "ParentId", "FieldId", "ListFieldId", "OperationKey",
              "Visible", "Invisible", "Lock", "Enabled", "MustInput"}
    stack = [(root, "pc")]
    while stack:
        node, view = stack.pop()
        tag = node.tag.rsplit("}", 1)[-1]
        view = views.get(tag, view)
        stack.extend((child, view) for child in reversed(node))
        if not tag.endswith("Ap"):
            continue
        props = {p.tag.rsplit("}", 1)[-1]: p for p in node}
        key = (props["Key"].text or "").strip() if "Key" in props else ""
        if key not in keys:
            continue
        yield {"view": view, "tag": tag, "key": key, **properties(node, fields)}


def xml_details(root, control_keys=(), required=False):
    def tag(node):
        return node.tag.rsplit("}", 1)[-1]

    units = [root] if tag(root) in DESIGN_TAGS else [unit for group in root if tag(group) == "DesignMetas"
                                                     for unit in group if tag(unit) in DESIGN_TAGS]
    names, identities, references = set(), set(), set()
    for unit in units:
        for node in unit:
            text = (node.text or "").strip()
            if tag(node) == "Number" and text:
                names.add(text)
            if tag(node) in {"Number", "Id"} and text:
                identities.add(text)
    for node in root.iter():
        kind = tag(node)
        if kind in REFERENCE_TAGS:
            if kind == "InheritPath":
                references.update(part.strip() for part in (node.text or "").split(",") if part.strip())
            elif node.text and node.text.strip():
                references.add(node.text.strip())
    # Language DesignFormMetaL / DesignEntityMetaL use the envelope version, not the design tag list.
    declared = [guard.child_text(node, "Number") for group in root if tag(group) == "DesignMetas" for node in group]
    return {"packageId": guard.child_text(root, "Id"), "packageVersion": guard.child_text(root, "Version"),
            "controls": list(selected_controls(root, control_keys)) if control_keys else [],
            "required": list(required_declarations(root)) if required else [],
            "declared": declared,
            "logicalNames": sorted(names), "identities": sorted(identities), "references": sorted(references)}


def inventory(path, raw, control_keys=(), required=False):
    info = guard.inspect_package(path, raw, xml_details=lambda root: xml_details(root, control_keys, required))
    if not guard.valid(info):
        raise ValueError("invalid archive or XML")
    # A language member identifies its owner by object, root ID and version.
    owners = set()
    for item in info["xml"]:
        member = Path(item["entry"])
        if member.suffix.lower() == ".dym":
            if member.stem in item["logicalNames"]:
                owners.add((member.stem, item["packageId"], item["packageVersion"]))
    for item in info["xml"]:
        member = Path(item["entry"])
        if member.suffix.lower() == ".dymx":
            number = member.name.split(".", 1)[0]
            key = (number, item["packageId"], item["packageVersion"])
            if not all(key) or key not in owners or set(item["declared"]) != {number}:
                raise ValueError(f"language-owner-version-mismatch: {member.name}")
    names = sorted({name for item in info["xml"] for name in item["logicalNames"]})
    if not names:
        raise ValueError("missing logical metadata name")
    selected = defaultdict(list)
    for item in info["xml"]:
        for ctrl in item["controls"]:
            selected[ctrl["key"]].append({"member": item["entry"], **ctrl})
    return {"names": names, "members": guard.member_hashes(path, info),
            **({"controls": dict(selected)} if control_keys else {}),
            **({"required": [{"member": item["entry"], **decl} for item in info["xml"]
                             for decl in item["required"]]} if required else {}),
            "identities": sorted({key for item in info["xml"] for key in item["identities"]}),
            "references": sorted({key for item in info["xml"] for key in item["references"]})}


def snapshot(root, side, prior, current, issues, counts, control_keys=(), required=False):
    indexed = {}
    for relative, path in sorted(guard.batch_files(root).items()):
        try:
            raw = read_input(path)
            fingerprint = guard.sha256_bytes(raw)
            item = current.get(fingerprint) or prior.get(fingerprint)
            if item is None:
                counts["inventoryChecked"] += 1
                item = inventory(path, raw, control_keys, required)
            else:
                counts["inventoryReused"] += 1
        except (OSError, ValueError, RuntimeError) as exc:
            issues.append({"code": "invalid-package", "side": side, "path": relative,
                           "reason": str(exc) if isinstance(exc, ValueError) else type(exc).__name__})
            continue
        current[fingerprint] = item
        name = " / ".join(item["names"])
        if name in indexed:
            issues.append({"code": "duplicate-logical-name", "side": side, "name": name,
                           "paths": [indexed[name]["path"], relative]})
            continue
        indexed[name] = {**item, "path": relative, "sha256": fingerprint, "content": digest(item["members"])}
    return indexed


def associations(packages, side, issues, previous_owners=None):
    owners = defaultdict(set)
    for name, package in packages.items():
        for key in package["identities"]:
            owners[key].add(name)
    for key, matches in owners.items():
        if len(matches) > 1:
            issues.append({"code": "ambiguous-reference-target", "side": side, "identity": key,
                           "targets": sorted(matches)})
    edges = {}
    for name, package in packages.items():
        targets = set()
        for key in package["references"]:
            targets.update(owners.get(key, ()))
            if key not in owners and previous_owners and key in previous_owners:
                issues.append({"code": "removed-reference-target", "name": name, "identity": key,
                               "targets": sorted(previous_owners[key])})
        edges[name] = targets - {name}
    return owners, edges


def related(start, graph):
    seen = {start}
    pending = [start]
    while pending:
        for name in graph.get(pending.pop(), ()):
            if name in seen:
                continue
            seen.add(name)
            pending.append(name)
    return seen - {start}


def difference(before, candidate):
    after_members = candidate["members"] if candidate else {}
    before_members = before["members"] if before else {}
    names = before_members.keys() | after_members.keys()
    changed = [name for name in sorted(names) if before_members.get(name) != after_members.get(name)]
    action = "added" if before is None else "removed" if candidate is None else "changed" if changed else "unchanged"
    return {"action": action, "changedMembers": changed,
            "before": {k: before[k] for k in ("path", "sha256")} if before else None,
            "candidate": {k: candidate[k] for k in ("path", "sha256")} if candidate else None}


def review_batch(args):
    before_root, candidate_root = (path.resolve(strict=True) for path in (args.before, args.candidate))
    if (before_root == candidate_root or before_root in candidate_root.parents or candidate_root in before_root.parents
            or not before_root.is_dir() or not candidate_root.is_dir()):
        raise ValueError("use independent snapshot directories")
    output = args.report.resolve()
    if (args.report.is_symlink() or output.suffix.lower() != ".json"
            or any(root in output.parents or root == output for root in (before_root, candidate_root))):
        raise ValueError("JSON report must be outside both snapshots")
    runtime = getattr(args, "runtime_entity", ())
    sources = [*runtime, *args.template, *([args.function_registry] if args.function_registry else [])]
    if any(path.resolve(strict=True) == output for path in sources):
        raise ValueError("report must not overwrite a validation input")
    if args.review_layout and not args.template:
        raise ValueError("布局核对需要同版祖先模板 --template")

    code_paths = [Path(__file__), Path(guard.__file__), Path(__file__).with_name("metadata_group.py")]
    checker = digest([sys.version, *(guard.sha256_bytes(path.read_bytes()) for path in code_paths)])
    prior = {"inventory": {}, "passed": {}, "rows": {}} if args.force else read_receipts(output, checker)
    inputs = {path: read_input(path) for path in dict.fromkeys(sources)}
    snapshots = guard.runtime_snapshots(runtime, inputs)
    runtime_keys = {name: [str(path), guard.sha256_bytes(inputs[path])]
                    for name, path in zip(snapshots, runtime)}
    rules = digest([args.review_layout, [(path.suffix.lower(), guard.sha256_bytes(inputs[path])) for path in args.template],
                    guard.sha256_bytes(inputs[args.function_registry]) if args.function_registry else None])
    templates = guard.formula_templates(args.template, inputs)
    registry = guard.review_registry(args.function_registry, inputs.get(args.function_registry))
    counts = dict(inventoryChecked=0, inventoryReused=0, localChecked=0, localReused=0, associationChecks=1)
    issues, inventories, passed = [], {}, {}
    keys = set(getattr(args, "control_key", None) or ())
    if any(not key.strip() or key.strip() != key for key in keys):
        raise ValueError("control keys must be nonempty without surrounding whitespace")
    # Rebuild a changed projection without discarding successful formula checks.
    required = getattr(args, "review_required", False)
    same = prior.get("controlKeys", []) == sorted(keys) and prior.get("reviewRequired", False) == required
    cached = prior["inventory"] if same else {}
    before = snapshot(before_root, "before", cached, inventories, issues, counts, keys, required)
    candidate = snapshot(candidate_root, "candidate", cached, inventories, issues, counts, keys, required)
    incomplete = {item["side"] for item in issues}
    if not before and not candidate:
        issues.append({"code": "empty-batch"})
    owners, old_edges = associations(before, "before", issues)
    _, edges = associations(candidate, "candidate", issues, owners)
    names = sorted(before.keys() | candidate.keys())
    rows = {name: difference(before.get(name), candidate.get(name)) for name in names}
    if required:
        for name, row in rows.items():
            row["required"] = {"before": before.get(name, {}).get("required", []),
                               "candidate": candidate.get(name, {}).get("required", [])}
    controls = []
    if keys:
        for name, row in rows.items():
            left = before.get(name, {}).get("controls", {})
            right = candidate.get(name, {}).get("controls", {})
            row["controls"] = [{"name": name, "key": key, "before": left.get(key, []),
                                "candidate": right.get(key, [])} for key in sorted(left.keys() | right.keys())]
            controls.extend(row["controls"])
    reverse = defaultdict(set)
    for graph in (old_edges, edges):
        for consumer, dependencies in graph.items():
            for dependency in dependencies:
                reverse[dependency].add(consumer)
    for name, row in rows.items():
        if ((row["action"] == "added" and "before" in incomplete)
                or (row["action"] == "removed" and "candidate" in incomplete)):
            row["action"] = "unresolved"
        row["dependencies"] = sorted(edges.get(name, ()))
        row["previousDependencies"] = sorted(old_edges.get(name, ()))
        row["affectedDependents"] = sorted(related(name, reverse)) if row["action"] != "unchanged" else []
        package = candidate.get(name)
        if package is None:
            continue
        dependencies = sorted((key, candidate[key]["content"]) for key in related(name, edges))
        evidence = [runtime_keys.get(number.lower()) for number in package["names"]]
        receipt = digest([rules, row["before"], package["sha256"], dependencies, evidence])
        review = prior["rows"].get(prior["passed"].get(receipt), {}).get("review")
        if review is None:
            counts["localChecked"] += 1
            path = candidate_root / package["path"]
            try:
                raw = read_input(path)
                if guard.sha256_bytes(raw) != package["sha256"]:
                    raise ValueError("candidate changed during review")
                review = guard.formula_package(path, registry, templates, args.review_layout, raw)
                guard.check_runtime_references([review], snapshots=snapshots)
            except (OSError, ValueError, RuntimeError) as exc:
                review = {"error": str(exc) if isinstance(exc, ValueError) else type(exc).__name__}
        else:
            counts["localReused"] += 1
        row["review"] = review
        _, exit_code = guard.formula_report([review], registry)
        if exit_code:
            issues.append({"code": "local-review-failed", "name": name})
        else:
            passed[receipt] = name

    changes = Counter(row["action"] for row in rows.values())
    summary = {"report": str(output), "changes": {name: changes[name] for name in
                                                    ("changed", "unchanged", "added", "removed", "unresolved")},
               "impacted": len({dep for row in rows.values() for dep in row["affectedDependents"]}),
               "checks": counts, "failures": dict(Counter(item["code"] for item in issues))}
    refs = [ref for row in rows.values() for ref in row.get("review", {}).get("referenceFindings", [])
            if ref["status"] != "projected"]
    if getattr(args, "brief", False) and refs:
        summary["unresolvedReferences"] = len(refs)
        summary["firstReference"] = refs[0]
    write_report(output, {"checker": checker, "rules": rules, "summary": summary, "rows": rows,
                          **({"reviewRequired": True} if required else {}),
                          **({"controlKeys": sorted(keys)} if keys else {}),
                          "issues": issues, "inventory": inventories, "passed": passed})
    if getattr(args, "brief", False):
        summary = {"report": str(output), "changes": summary["changes"], "failures": summary["failures"],
                   "issues": issues[:10], "references": refs[:10], "unresolvedReferences": len(refs)}
    if keys:
        summary["controls"] = controls[:10] if getattr(args, "brief", False) else controls
        summary["controlCount"] = len(controls)
        summary["unmatchedControlKeys"] = sorted(keys - {c["key"] for c in controls})
    if required:
        def project(entries):
            if not getattr(args, "brief", False):
                return entries
            ops = [e for e in entries if "operation" in e]
            return {"fields": sum("field" in e for e in entries), "buttons": sum("button" in e for e in entries),
                    "operationCount": len(ops),
                    "operations": [{"operation": e["operation"], "validation": e["validation"]} for e in ops[:10]]}
        summary["required"] = {name: {side: project(entries) for side, entries in rows[name]["required"].items()}
                               for name in (names[:10] if getattr(args, "brief", False) else names)}
        summary["requiredObjectCount"] = len(names)
    return summary, 2 if issues else 0
