"""Read-only checks for Kingdee exports and normalized, de-identified execution evidence."""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from decimal import Decimal
from io import BytesIO
from itertools import zip_longest
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile


def require(condition, why):
    if not condition:
        raise ValueError(why)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "重复的对象或字段")
        result[key] = value
    return result


def strings(data, *keys):
    require(isinstance(data, dict), "需要对象")
    for key in keys:
        require(isinstance(data.get(key), str) and data[key].strip(), "缺少字段 " + key)


def records(items):
    require(isinstance(items, list) and items, "记录列表不能为空")
    for item in items:
        strings(item, "id")
    return unique((item["id"], item) for item in items)


def package(path):
    # Also accept a layout-only .dym for dependency inspection, never for entity checks.
    require(path.is_file() and path.suffix.lower() == ".zip" and path.stat().st_size <= 50*1024**2, "ZIP 不存在或过大")
    content = path.read_bytes()
    with ZipFile(BytesIO(content)) as z:
        members = [i for i in z.infolist() if i.filename.lower().endswith(".dym")]
        require(len(members) == 1 and members[0].file_size <= 20*1024**2, "需要一个普通 .dym 主包")
        raw = z.read(members[0])
    require(b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(), "不接受外部声明")
    root = ET.fromstring(raw)
    designs = root.findall("./DesignMetas/*")
    keys = {d.findtext("Number") for d in designs}
    require(root.tag == "DeployMetadata" and len(keys) == 1 and all(keys), "元数据对象不唯一")
    key = keys.pop()
    versions = unique((d.tag, d.findtext("Version")) for d in designs)
    require(all(versions.values()), "缺少设计版本")
    nodes = root.findall("./DesignMetas/DesignEntityMeta/DataXml/EntityMetadata/Items/*")
    values = [(s.text or "").strip().lower() for n in nodes
              if n.tag in ("BaseEntity", "BillEntity") and n.findtext("Key") == key
              for s in n.findall("./BusinessControl/BusinessControl/CodeNumber")]
    identities, dependencies = set(), set()
    for unit in designs:
        if unit.tag not in ("DesignFormMeta", "DesignEntityMeta"):
            continue
        kind = unit.tag
        for header in (unit, *unit.findall("DataXml/*")):
            if ident := header.findtext("Id"):
                identities.add((kind, ident))
            ancestors = header.findtext("InheritPath", "").split(",")
            ancestors.append(header.findtext("ParentId", ""))
            parent = header.findtext("ParentId", "").strip()
            for ancestor in ancestors:
                if key_id := ancestor.strip():
                    dependencies.add((kind, key_id, "ParentId" if key_id == parent else "InheritPath"))
            if entity := header.findtext("EntityId"):
                dependencies.add(("DesignEntityMeta", entity.strip(), "EntityId"))
    return dict(id=key, versions=versions, switches=values, sha256=hashlib.sha256(content).hexdigest(),
                identities=identities, dependencies=dependencies,
                field_refs={(n.tag, n.text.strip()) for n in root.iter() if n.tag in {"BaseEntityId", "BillEntityId"} and n.text},
                classes=sorted({n.text.strip() for n in root.iter("ClassName") if n.text and n.text.strip()}))


def load_packages(base, paths):
    require(isinstance(paths, list), "需要包路径数组")
    return unique((p["id"], p) for p in (package(base / path) for path in paths))


def quantity(data, base):
    """Compare typed/pasted input at blur, without presuming a save or an integer-only domain."""
    steps = records(data["steps"])
    issues = []
    for key, step in steps.items():
        strings(step, "method", "input", "blur", "expected")
        require(step["method"] in {"keyboard", "paste", "edit"}, "需要真实输入方式")
        require(step["expected"] in {"preserve", "reject", "defer"}, "需要独立的失焦预期")
        value = step["input"]
        require(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", value), "输入须为十进制原文")
        after = step["blur"]
        rejected = step.get("rejected", False)
        require(type(rejected) is bool, "失焦拒绝状态无效")
        if rejected:
            strings(step, "messageRef")
            if step["expected"] == "preserve":
                issues.append([key, "unexpected_rejection"])
        elif not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", after):
            issues.append([key, "missing_value"])
        elif Decimal(after) != Decimal(value):
            issues.append([key, "silent_value_change"])
        elif step["expected"] == "reject":
            issues.append([key, "missing_rejection"])
        if "expectedDisplay" in step:
            strings(step, "expectedDisplay", "head", "footer")
            if step["head"] != step["expectedDisplay"] or step["footer"] != step["expectedDisplay"]:
                issues.append([key, "total_display"])
    return issues, {"checked": len(steps), "scope": "blur", "saveVerified": False}


def coding(data, base):
    expected = data["expected"]
    require(isinstance(expected, dict) and expected, "需要目标实体及设计版本")
    actual = load_packages(base, data["exports"])
    issues = []
    for k in sorted(expected.keys() | actual.keys()):
        if k not in actual or k not in expected:
            issues.append([k, "scope"])
        elif not expected[k] or expected[k] != actual[k]["versions"].get("DesignEntityMeta"):
            issues.append([k, "entity_version"])
        elif actual[k]["switches"] not in (["true"], ["1"]):
            issues.append([k, "CodeNumber"])
    return issues, {"entities": sorted(actual), "readback": {
        key: {"version": pkg["versions"].get("DesignEntityMeta"), "enabled": pkg["switches"] in (["true"], ["1"])}
        for key, pkg in sorted(actual.items())}}


def regression(data, base):
    """Plan the next checks from a fixed scope. Never run or retry an operation."""
    versions = data["versions"]
    require(isinstance(versions, dict) and versions, "需要本轮版本与条件")
    strings(versions, *versions)
    cases = data["cases"]
    by_id = records(cases)
    issues = []
    required = data.get("requiredCases")
    if required is not None:
        require(isinstance(required, list) and required
                and all(isinstance(key, str) and key.strip() for key in required)
                and len(required) == len(set(required)), "必测项须为不重复的非空用例标识数组")
        issues.extend([key, "missing_case"] for key in required if key not in by_id)
    decisions = {k: [] for k in ("reuse", "run", "retest", "diagnose", "blocked")}
    for case in cases:
        key, deps = case["id"], case["depends"]
        require(isinstance(deps, list) and deps and len(set(deps)) == len(deps)
                and set(deps) <= versions.keys(), "用例依赖缺失或重复")
        history = case["attempts"]
        require(isinstance(history, list), "用例执行记录必须是数组")
        ordinal = 0
        decision = "run"
        for attempt in history:
            strings(attempt, "result", "evidence")
            order = attempt.get("round", ordinal + 1)
            require(type(order) is int and order > ordinal, "执行记录顺序错误")
            ordinal = order
            outcome = attempt["result"]
            require(outcome in ("pass", "fail", "blocked"), "无效的执行结论")
            snapshot = attempt["versions"]
            require(isinstance(snapshot, dict) and snapshot, "缺少执行时的条件")
            strings(snapshot, *snapshot)
            path = (base / attempt["evidence"]).resolve()
            require(base.resolve() in path.parents, "回执须位于证据目录内")
            present = path.is_file() and path.stat().st_size > 0
            if not present or snapshot != {dep: versions[dep] for dep in deps}:
                decision = "retest"
            else:
                decision = {"pass": "reuse", "fail": "diagnose", "blocked": "blocked"}[outcome]
        decisions[decision].append(key)
        if decision != "reuse":
            issues.append([key, decision])
    return issues, {"total": len(cases), "actions": decisions}


def native_number(data, base):
    """Compare standard, platform-assigned bill numbers without generating or editing them."""
    reference, target = data["reference"], data["target"]
    for spec in (reference, target):
        strings(spec, "form")
        require(isinstance(spec["bindings"], dict), "缺少运行态编码插件挂载次数")
        require(spec["form"].strip() != "-", "缺少表单标识")
        for key in {"form", "save", "submit", "submitandnew"}.union(spec["bindings"]):
            count = spec["bindings"].get(key)
            require(type(count) is int and count >= 0, "未核实编码插件挂载 " + key)
    require(reference["form"].strip().casefold() != target["form"].strip().casefold(), "需独立的同类标准单据")
    expected = reference["bindings"]
    require(all(expected[k] == 1 for k in ("form", "save", "submit")), "标准样本缺少唯一的原生表单或操作编码插件")
    issues = []
    for key in sorted(expected.keys() | target["bindings"].keys()):
        if expected.get(key) != target["bindings"].get(key):
            issues.append(["binding", key])
    seen = set()
    cases = data["cases"]
    require(isinstance(cases, list) and cases, "缺少实际新增记录")
    for index, case in enumerate(cases, 1):
        fields = ("opened", "saved", "listed", "reopened", "persisted", "saved_id", "persisted_id")
        strings(case, *fields)
        require(all(case[k].strip() != "-" for k in fields), "缺少实际编号或主键")
        require(type(case.get("first_save")) is bool, "需确认是否为首次保存")
        if not case["first_save"]:
            issues.append([index, "retry"])
        if case["saved_id"] != case["persisted_id"] or case["saved_id"] in seen:
            issues.append([index, "identity"])
        seen.add(case["saved_id"])
        for stage in ("saved", "listed", "reopened", "persisted"):
            if case[stage] != case["opened"]:
                issues.append([index, stage])
    return issues, {"records": len(cases)}


def serial(data, base):
    seen = {}
    claims = {}
    saved, numbers = set(), set()
    issues = []
    steps = data["steps"]
    require(isinstance(steps, list) and steps, "需要预览与保存的有序轨迹")
    for i, step in enumerate(steps, 1):
        strings(step, "page", "type", "company", "short", "number", "op")
        page, group, number = step["page"], step["type"], step["number"]
        require(step["op"] in ("preview", "save") and type(step["allocations"]) is int, "无效的动作或计数")
        parts = number.split("-")
        if len(parts) != 3 or parts[:2] != [step["company"], step["short"]] or not re.fullmatch(
                r"[0-9]{4}", parts[-1]) or parts[-1] == "0000" or len(number) > 30:
            issues.append([i, "number"])
            continue
        if not all(re.fullmatch(r"[A-Za-z0-9]+", part) for part in parts[:2]):
            issues.append([i, "short_code"])
        key = (group, parts[-1])
        last = seen.get(page)
        if page in saved or (key in claims and claims[key] != page):
            issues.append([i, "reuse"])
        same = last and last[0] == group
        reused = claims.get(key) == page and step.get("held") is True
        if (same and last[1] != parts[-1]) or step["allocations"] != (0 if same or reused else 1):
            issues.append([i, "allocation"])
        if step["op"] == "save":
            if last and (last[2] != number or not same or step.get("held") is not True):
                issues.append([i, "preview_save"])
            if number in numbers:
                issues.append([i, "duplicate_number"])
            numbers.add(number)
            saved.add(page)
        claims[key], seen[page] = page, (group, parts[-1], number)
    if not seen or set(seen) != saved:
        issues.append(["batch", "missing_save"])
    return issues, {"steps": len(steps), "pages": len(seen),
                    "allocations": sum(step["allocations"] for step in steps), "saved_pages": len(saved)}


def events(data, base):
    actions = records(data["expected"])
    require(isinstance(data["observed"], list), "实际回读须为数组")
    observed = records(data["observed"]) if data["observed"] else {}
    issues, used = [], set()
    for key in sorted(actions.keys() | observed.keys()):
        if key not in actions or key not in observed:
            issues.append([key, "unmatched"])
            continue
        a, b = actions[key], observed[key]
        strings(a, "direction", "version", "action", "record")
        if any(b.get(k) != a[k] for k in ("direction", "version", "action", "record")):
            issues.append([key, "wrong_target"])
        instance = b.get("instance")
        if not isinstance(instance, str) or not instance.strip() or instance in used or b.get("mode") != "EVENT" or b.get("status") != "Complete":
            issues.append([key, "event_not_completed"])
        if isinstance(instance, str):
            used.add(instance)
        src, dst = b.get("source"), b.get("target")
        if not isinstance(src, dict) or not isinstance(dst, dict) or not src or not dst:
            issues.append([key, "missing_readback"])
            continue
        stamp = src.get("modified")
        if not isinstance(stamp, str) or not stamp or stamp != dst.get("modified"):
            issues.append([key, "modified"])
        else:
            try:
                require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+-]+Z?", stamp)
                        and datetime.fromisoformat(stamp.replace("Z", "+00:00")).tzinfo, "时间须含时区")
            except (ValueError, TypeError):
                issues.append([key, "modified"])
        require(isinstance(a.get("fields"), list) and a["fields"] and all(isinstance(f, str) and f for f in a["fields"]), "需要明确核对字段")
        values = a.get("values", {})
        require(isinstance(values, dict) and set(values) <= set(a["fields"]), "预期值超出核对字段")
        if any(f not in src or f not in dst or type(src[f]) is not type(dst[f]) or src[f] != dst[f]
               or (f in values and (type(src[f]) is not type(values[f]) or src[f] != values[f]))
               for f in a["fields"]):
            issues.append([key, "fields"])
    # Include both timestamps even on success so later reports can use the verified evidence directly.
    failed = {row[0] for row in issues}
    audit = []
    for key in actions:
        receipt = observed.get(key, {})
        times = {}
        for side in ("source", "target"):
            obj = receipt.get(side)
            stamp = obj.get("modified") if isinstance(obj, dict) else None
            times[side + "_modified"] = stamp if isinstance(stamp, str) and re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.+-]+Z?", stamp) else None
        audit.append({"id": key, "result": "BLOCK" if key in failed else "PASS", **times})
    return issues, {"checked": len(actions), "audit": audit}


def sources(base, repositories):
    require(isinstance(repositories, list) and repositories, "缺少目标仓库")
    available, commits = set(), []
    for repo in repositories:
        strings(repo, "path", "commit")
        rev = repo["commit"]
        require(re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", rev), "目标须固定到完整提交")
        tree = subprocess.check_output(["git", "-C", str((base / repo["path"]).resolve()), "ls-tree", "-rz",
                                        "--name-only", rev], stderr=subprocess.DEVNULL, timeout=30,
                                       env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"))
        for name in tree.decode().split("\0"):
            path = "/" + name
            if "/src/main/java/" in path and path.endswith(".java"):
                available.add(path.split("/src/main/java/")[-1][:-5].replace("/", "."))
        commits.append(rev)
    return available, sorted(commits)


def dependent_risks(packages, blocked):
    """Trace only in-batch inheritance and shared entity references, not ordinary field links."""
    owners = unique((key, name) for name, pkg in packages.items() for key in pkg["identities"])
    parents = {name: set() for name in packages}
    links = set()
    for name, package in packages.items():
        for kind, target, relation in package["dependencies"]:
            owner = owners.get((kind, target))
            if owner and owner != name:
                parents[name].add(owner)
                links.add((name, relation, target, owner))
    risks = {}
    for name, direct in parents.items():
        seen, pending = {name}, list(direct)
        while pending:
            parent = pending.pop()
            if parent not in seen:
                seen.add(parent)
                pending.extend(parents[parent])
        if affected := (seen - {name}) & blocked:
            risks[name] = sorted(affected)
    affected = blocked | risks.keys()
    links = {link for link in links if link[3] in affected}
    for name, package in packages.items():
        for relation, target in package["field_refs"]:
            owner = owners.get(("DesignEntityMeta", target))
            if owner in affected and owner != name:
                links.add((name, relation, target, owner))
    return risks, sorted(links)


def bindings(data, base):
    strings(data, "prefix")
    require(data["prefix"].endswith("."), "命名空间须以点结尾")
    before = load_packages(base, data["before"])
    candidate = load_packages(base, data["candidate"])
    require(isinstance(data["absent"], list) and len(data["absent"]) == len(set(data["absent"])),
            "须明确原无对象的清单，不得重复")
    absent = set(data["absent"])
    require(candidate and not absent & before.keys() and (absent | before.keys()) == candidate.keys(),
            "每个候选须有唯一原件或已核实原无该对象")
    available, commits = sources(base, data["repositories"])
    issues, changed = [], []
    if "proposal" in data:
        require(isinstance(data["proposal"], list) and len(data["proposal"]) == len(set(data["proposal"]))
                and set(data["proposal"]) <= set(candidate), "拟选包必须属于此批次且不重复")
    jars = data.get("runtime_jars", [])
    deployed = set()
    require(isinstance(jars, list), "需要运行包路径数组")
    for path in jars:
        with ZipFile(base / path) as jar:
            for entry in jar.infolist():
                if entry.filename.endswith(".class") and entry.file_size > 4:
                    with jar.open(entry) as stream:
                        require(stream.read(4) == bytes.fromhex("cafebabe"), "运行包中存在无效 class 文件")
                    deployed.add(entry.filename[:-6].replace("/", "."))
    effective = candidate
    restored = []
    # Limit the rollback selection independently of the full-batch dependency report.
    if "restore" in data:
        require(isinstance(data["restore"], list) and len(data["restore"]) == len(set(data["restore"])),
                "回退范围须为不重复的对象清单")
        expected = set(data["restore"])
        require(expected and expected <= before.keys(), "待恢复对象没有原包")
        actual = load_packages(base, data["after"])
        for obj, current in sorted(candidate.items()):
            target = before[obj] if obj in expected else current
            if actual.get(obj, {}).get("sha256") != target["sha256"]:
                issues.append([obj, "unexpected_content"])
            elif obj in expected:
                restored.append(obj)
        if actual.keys() - candidate.keys():
            issues.append(["batch", "extra_object"])
        effective = actual
    elif "after" in data:
        raise ValueError("回退回读缺少明确恢复清单")
    for obj, pkg in sorted(effective.items()):
        old = set(before.get(obj, {}).get("classes", []))
        for name in sorted(k for k in pkg["classes"] if k.startswith(data["prefix"])):
            kind = "existing" if name in old else "added"
            changed.append([obj, name, kind])
            if name not in available:
                issues.append([obj, name, kind, "missing_source"])
            if name not in deployed:
                issues.append([obj, name, kind, "missing_class" if jars else "runtime_unknown"])
    blocked = {entry[0] for entry in issues}
    if "batch" in blocked:
        blocked = set(candidate)
    risks, links = dependent_risks(effective, blocked)
    blocked.update(risks)
    proposed = set(data.get("proposal", list(candidate)))
    details = {"commits": commits, "references": changed, "restored": restored,
               "blocked": sorted(blocked), "excluded_from_proposal": sorted(proposed & blocked),
               "remaining_for_review": sorted(proposed - blocked)}
    if risks:
        details["dependency_risks"] = risks
    if links and "restore" not in data:
        details["dependency_links"] = links
    if not issues and data.get("environment") and "proposal" in data and "restore" not in data:
        strings(data, "environment")
        details.update(environment=data["environment"], prefix=data["prefix"],
                       proposed_sha256={key: candidate[key]["sha256"] for key in sorted(proposed)})
    return issues, details


def delta(data, base, *, show_values=False):
    """Compare normalized readbacks with independently specified row changes."""
    strings(data, "environment", "request", "target")
    identity = {key: data[key] for key in ("environment", "request", "target")}
    expected = records(data["tables"])
    snapshots = []
    for phase in ("before", "after"):
        readback = data[phase]
        require(all(readback.get(k) == v for k, v in identity.items()) and readback.get("phase") == phase,
                "回读环境、对象、操作或时间点不符")
        tables = records(readback["tables"])
        require(tables.keys() == expected.keys(), "回读表范围与验收范围不同")
        snapshots.append(tables)

    def index(rows, keys):
        require(isinstance(rows, list), "缺少行集合")
        result = {}
        for row in rows:
            strings(row, *keys)
            require(all(v is None or isinstance(v, (str, int, bool)) for v in row.values()),
                    "使用扁平字段，精确小数按规范化文本提供")
            pk = tuple(row[k] for k in keys)
            require(pk not in result, "回读主键重复")
            result[pk] = row
        return result

    def fields(left, right):
        return sorted(k for k in left.keys() | right.keys()
                      if k not in left or k not in right or type(left[k]) != type(right[k]) or left[k] != right[k])

    issues, changes, values, coverage = [], [], [], []

    def mismatch(name, pk, phase, columns, expected_row, observed_row):
        issues.append([name, pk, phase, columns])
        if show_values:
            values.append(dict(table=name, key=pk, phase=phase,
                               expected={k: expected_row[k] for k in columns if k in expected_row},
                               observed={k: observed_row[k] for k in columns if k in observed_row}))

    for name, table in expected.items():
        keys = table["keys"]
        require(isinstance(keys, list) and keys and all(isinstance(k, str) and k.strip() for k in keys)
                and len(set(keys)) == len(keys), "需要明确且唯一的主键字段")
        old, new = (index(tables[name]["rows"], keys) for tables in snapshots)
        want_old, want_new = (index(table[key], keys) for key in ("before", "after"))
        first_issue, first_change = len(issues), len(changes)
        for pk in sorted(old.keys() | new.keys() | want_old.keys() | want_new.keys()):
            changed = fields(old.get(pk, {}), new.get(pk, {}))
            if changed:
                changes.append([name, pk, changed])
            if pk not in want_old and pk not in want_new:
                if changed:
                    mismatch(name, pk, "unexpected_change", changed, old.get(pk, {}), new.get(pk, {}))
                continue
            for phase, actual, wanted in (("before", old, want_old), ("after", new, want_new)):
                columns = fields(actual.get(pk, {}), wanted.get(pk, {}))
                if columns:
                    mismatch(name, pk, phase, columns, wanted.get(pk, {}), actual.get(pk, {}))
        if show_values:
            count = len(issues) - first_issue
            coverage.append(dict(table=name, keys=keys, beforeRows=len(old), afterRows=len(new),
                                 changedRows=len(changes) - first_change, issueCount=count,
                                 result="BLOCK" if count else "PASS"))
    details = {"changes": changes}
    if show_values:
        details.update(differences=values, coverage=coverage)
    return issues, details


def transition(data, base):
    """Return the next permissible read-only decision, never issue the write."""
    strings(data, "environment", "target", "request", "expected", "state")
    state = data["state"]
    require(state in ("new", "submitted", "timeout", "completed", "failed", "restored"), "未知阶段")
    expected = {k: data[k] for k in ("environment", "target", "request")}
    scope = ("application", "action", "contentSha256")
    if any(key in data for key in scope):
        strings(data, *scope)
        require(re.fullmatch("[a-f0-9]{64}", data["contentSha256"]), "制品摘要无效")
        expected.update((key, data[key]) for key in scope)
    proof = data.get("observed")
    if not proof:
        return [["needs_readback"]], {"next": "READ_BACK"}
    require(isinstance(proof, dict), "回读必须是对象")
    if any(proof.get(k) != v for k, v in expected.items()):
        return [["identity_mismatch"]], {"next": "STOP"}
    if state == "restored":
        ok = (data.get("baseline") and proof.get("actual") == data["baseline"]
              and proof.get("candidate_active") is False and proof.get("status") == "Complete")
        return ([] if ok else [["recovery_not_verified"]]), {"next": "RESTORED" if ok else "STOP"}
    if state == "failed" or proof.get("status") == "Failed":
        return [["failed"]], {"next": "STOP_AND_REVIEW_RESTORE", "baseline": bool(data.get("baseline"))}
    if proof.get("status") == "Complete":
        if proof.get("actual") == data["expected"]:
            return [], {"next": "ALREADY_DONE"}
        return [["wrong_version"]], {"next": "STOP_AND_REVIEW_RESTORE", "baseline": bool(data.get("baseline"))}
    if proof.get("status") == "Running":
        return [["running"]], {"next": "READ_BACK"}
    if state == "new" and proof.get("status") == "Absent":
        return [["not_executed"]], {"next": "CHECK_AUTHORIZATION"}
    return [["uncertain"]], {"next": "READ_BACK"}


def report(data, base):
    """Compare a reviewed single-table export and two requests from the same run."""
    strings(data, "version", "scope", "baseline_sha256", "baseline", "export")
    require(re.fullmatch(r"[0-9a-f]{64}", data["baseline_sha256"]), "需要原审核件的 SHA-256")
    original, current = (base / data[key] for key in ("baseline", "export"))
    require(original.is_file() and current.is_file() and not original.samefile(current), "需要独立的原审核件和本轮导出")
    require(original.suffix.lower() == current.suffix.lower() == ".csv", "需要两份同口径 UTF-8 CSV")
    issues = []
    if hashlib.sha256(original.read_bytes()).hexdigest() != data["baseline_sha256"]:
        issues.append(["baseline", "wrong_file"])
    samples = data["samples"]
    require(isinstance(samples, list), "需要同一会话的分段测量")
    keys = ["first", "repeat", "confirm", "download"]
    seen, times, counts = set(), {}, []
    if [s.get("stage") for s in samples] != keys:
        issues.append(["samples", "stages"])
    for i, sample in enumerate(samples, 1):
        strings(sample, "id", "stage", "session", "seconds")
        tag = sample["stage"]
        if (sample["id"] in seen or sample["session"] != samples[0]["session"]
                or any(sample.get(k) != data[k] for k in ("scope", "version"))):
            issues.append([i, "identity"])
        if (sample.get("status") != "Complete" or sample.get("temporary_table") != "default"
                or sample.get("transaction") != "normal"):
            issues.append([i, "invalid_run"])
        seen.add(sample["id"])
        require(re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,9})?", sample["seconds"])
                and Decimal(sample["seconds"]) > 0, "耗时须为正数秒的十进制字符串")
        times[tag] = sample["seconds"]
        if tag in ("first", "repeat"):
            require(type(sample["rows"]) is int and sample["rows"] >= 0, "需要查询条数")
            counts.append(sample["rows"])
    size, columns, differences = 0, 0, 0
    with original.open(encoding="utf-8-sig", newline="") as a, current.open(encoding="utf-8-sig", newline="") as b:
        for n, (left, right) in enumerate(zip_longest(csv.reader(a, strict=True), csv.reader(b, strict=True)), 1):
            if n == 1:
                require(left and any(left), "基线缺少表头")
                columns = len(left)
            if left is not None:
                size += 1
            if (not left or not right or len(left) != columns or len(right) != columns) and len(issues) < 10:
                issues.append([n, "shape"])
            for c, (old, new) in enumerate(zip_longest(left or [], right or []), 1):
                if old != new:
                    differences += 1
                    if differences <= 5:
                        issues.append([n, c, "cell"])
    require(size > 0, "空审核件")
    if counts != [size-1, size-1]:
        issues.append(["samples", "row_count"])
    total = None
    if not issues:
        total = str(Decimal(times["confirm"]) + Decimal(times["download"]))
    return issues, {"rows": size - 1, "columns": columns, "different_cells": differences,
                    "seconds": times, "accepted_export_request_seconds": total}


WORKFLOWS = {
    "regression": ("regression",),
    "native-number": ("native-number",),
    "team-number": ("coding", "serial"),
    "sync": ("events",),
    "release": ("bindings",),
    "rollback": ("bindings",),
    "resume": ("transition",),
    "delta": ("delta",),
    "report": ("report",),
}


def read_manifest(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique, parse_constant=invalid_number)


def workflow(name, base, *, show_values=False):
    require(base.is_dir(), "工作流需要证据目录")
    issues, results = [], {}
    for key in WORKFLOWS[name]:
        path = base / (key + ".json")
        if not path.is_file():
            issues.append([key, "missing_evidence"])
            continue
        data = read_manifest(path)
        require(isinstance(data, dict) and data.get("kind") == key, "检查类型与文件名不符")
        if name == "rollback":
            require("restore" in data and "after" in data, "回退需要授权清单及全批回读")
        if name == "release":
            require("restore" not in data and data.get("proposal"), "发布预检需要明确拟导入清单")
        results[key] = assess(data, base, show_values=show_values)
        if results[key]["result"] != "PASS":
            issues.append([key, "blocked"])
    return {"workflow": name, "result": "BLOCK" if issues else "PASS", "issues": issues, "checks": results}


CHECKS = {"delta": delta, "regression": regression, "native-number": native_number, "quantity": quantity, "report": report, "coding": coding, "serial": serial, "events": events, "bindings": bindings, "transition": transition}


def assess(data, base, *, show_values=False):
    require(isinstance(data, dict) and data.get("kind") in CHECKS, "检查类型错误")
    if show_values:
        require(data["kind"] == "delta", "--values 仅用于已脱敏的 delta 清单")
        issues, details = delta(data, base, show_values=True)
    else:
        issues, details = CHECKS[data["kind"]](data, base)
    return {"kind": data["kind"], "result": "BLOCK" if issues else "PASS", "issues": issues, **details}


def invalid_number(_):
    raise ValueError("JSON 数值不合法")


def main():
    parser = argparse.ArgumentParser(description="离线核对回归范围、编码、预览、同步、依赖、回退、报表与操作回执。只读，不操作现场。")
    parser.add_argument("--values", action="store_true", help="仅对已脱敏的 delta 输出各表覆盖范围、差异键的预期与实际值")
    parser.add_argument("--workflow", choices=sorted(WORKFLOWS), help="按流程检查全部必需文件")
    parser.add_argument("manifest", type=Path, help="单个 JSON，或指定流程所需的证据目录")
    args = parser.parse_args()
    try:
        path = args.manifest.resolve()
        if args.workflow:
            require(not args.values or args.workflow == "delta", "--values 仅用于 delta")
            result = workflow(args.workflow, path, show_values=args.values)
        else:
            result = assess(read_manifest(path), path.parent, show_values=args.values)
    except (csv.Error, KeyError, TypeError, AttributeError, ValueError, OSError, BadZipFile,
            ET.ParseError, subprocess.SubprocessError, RuntimeError) as error:
        print(json.dumps({"result": "INVALID", "error": type(error).__name__,
                          "detail": str(error) if type(error) is ValueError else "请核对输入、版本及文件可读性"}, ensure_ascii=False))
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return int(bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
