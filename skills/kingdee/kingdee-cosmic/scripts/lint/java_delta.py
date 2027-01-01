"""按改前同版诊断核对本轮新增问题。只在临时基线中保存行和诊断的摘要。"""

import hashlib
import json
import os
import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(item, lines):
    message = item["message"]
    if item["rule_id"] in {"STYLE-032", "STYLE-034"}:
        # 组合诊断还列出其他成员的位置。用这些行的摘要区分平移和成员变化。
        match = re.search(r"行号 (\d+(?:, \d+)*)$", message)
        if match:
            rows = [int(n) for n in match[1].split(", ")]
            if all(0 < n <= len(lines) for n in rows):
                message = message[:match.start()] + ",".join(lines[n - 1] for n in rows)
    return digest("\n".join((item["severity"], item["rule_id"], message)))


def argument_sites(lines, warnings):
    """仅识别同一方法中单行局部声明沿用的弃用调用，逐个遮住简单变量实参。"""
    from .base import parse_java
    from .data_access import call_parts, text, walk

    tree, _ = parse_java(lines)
    if tree.root_node.has_error:
        return {}
    sites = {}
    for call in walk(tree.root_node):
        row = call.start_point[0] + 1
        if (row not in warnings or call.type != "method_invocation"
                or call.parent.type != "variable_declarator"):
            continue
        decl = call.parent.parent
        if decl.type != "local_variable_declaration" or text(decl) != lines[row - 1].strip():
            continue
        _, name, args = call_parts(call)
        if not re.search(r"(?<![a-zA-Z0-9_$])" + re.escape(name) + r"\(", warnings[row]):
            continue
        method = decl.parent.parent
        if method.type != "method_declaration" or method.parent.type != "class_body":
            continue
        owner = method.parent.parent.child_by_field_name("name")
        if not owner:
            continue
        header = method.text[:method.child_by_field_name("body").start_byte - method.start_byte]
        context = owner.text + b" " + header
        for arg in args:
            if arg.type == "identifier":
                start = arg.start_byte - decl.start_byte
                end = arg.end_byte - decl.start_byte
                masked = context + decl.text[:start] + b"?" + decl.text[end:]
                sites.setdefault(str(row), []).append(hashlib.sha256(masked).hexdigest())
    return sites


def snapshot(files, issues, compiler):
    result = {}
    findings = {str(path): [] for path in files}
    for item in issues:
        findings[str(Path(item["file"]).resolve())].append(item)
    for path in files:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        hashes = [digest(s) for s in lines]
        items = findings[str(path)]
        data = {"lines": hashes, "findings": [[i["line"], fingerprint(i, hashes)] for i in items]}
        warnings = {i["line"]: i["message"] for i in items if i["rule_id"] == "deprecation"}
        if warnings:
            counts = Counter(i["line"] for i in items if i["rule_id"] == "deprecation")
            data["sites"] = argument_sites(lines, {n: msg for n, msg in warnings.items() if counts[n] == 1})
        result[str(path)] = data
    return {"compiler": compiler, "files": result}


def compare(before, after, issues):
    if before["compiler"] != after["compiler"] or before["files"].keys() != after["files"].keys():
        raise ValueError("基线文件或编译环境不符，需核对改前证据。")
    existing = Counter()
    changed_args = Counter()
    for path, current in after["files"].items():
        original = before["files"][path]
        matcher = SequenceMatcher(None, original["lines"], current["lines"], autojunk=False)
        rows = {i + offset + 1: j + offset + 1
                for i, j, count in matcher.get_matching_blocks() for offset in range(count)}
        # 一对一替换，调用上下文和 javac 诊断都须匹配。新增、换重载和 removal 不借用基线。
        pairs = {i + 1: j + 1 for tag, i, end, j, stop in matcher.get_opcodes()
                 if tag == "replace" and end - i == stop - j == 1}
        for line, key in original["findings"]:
            if line in rows:
                existing[path, rows[line], key] += 1
            elif line in pairs:
                old = original.get("sites", {}).get(str(line), ())
                new = current.get("sites", {}).get(str(pairs[line]), ())
                if set(old).intersection(new):
                    changed_args[path, pairs[line], key] += 1

    added, kept = [], []
    for item in issues:
        path = str(Path(item["file"]).resolve())
        key = fingerprint(item, after["files"][path]["lines"])
        entry = (path, item["line"], key)
        if existing[entry]:
            existing[entry] -= 1
            kept.append(item)
        elif item["rule_id"] == "deprecation" and changed_args[entry]:
            changed_args[entry] -= 1
            kept.append(dict(item, review="原弃用调用仅变更变量实参，核对传参和结果。"))
        else:
            added.append(item)
    return added, kept


def report_delta(result, files, evidence, save, baseline, json_mode):
    data = json.loads(result.stdout)
    issues = data["issues"]
    if (result.returncode not in (0, 1) or data["summary"]["total_files"] != len(files)
            or any(i["rule_id"] in {"DATA-DEPENDENCY", "DATA-PARSE"} for i in issues)):
        raise ValueError("源码检查未完成，不能建立或比对基线。")
    for warning in evidence["warnings"]:
        path, line, category, message = re.match(
            r"^(.+?\.java):(\d+):.*?\[(deprecation|removal)\](.*)", warning).groups()
        issues.append({"file": os.path.relpath(evidence["root"] / path), "line": int(line),
                       "severity": "ERROR", "rule_id": category, "message": message.strip()})
    current = snapshot(files, issues, evidence["compiler"])
    if save:
        with Path(save).open("x", encoding="utf-8") as stream:
            json.dump(current, stream)
        output = {"baseline": save, "files": len(files), "findings": len(issues)}
        print(json.dumps(output, ensure_ascii=False) if json_mode else
              f"已记录 {len(files)} 个文件的 {len(issues)} 条改前诊断，仅作差异基线。")
        return 0

    before = json.loads(Path(baseline).read_text(encoding="utf-8"))
    added, kept = compare(before, current, issues)
    counts = Counter(i["severity"] for i in added)
    if json_mode:
        summary = {"total_files": len(files), "total_issues": len(added), "existing": len(kept),
                   "errors": counts["ERROR"], "warnings": counts["WARNING"], "infos": counts["INFO"],
                   "passed": not counts["ERROR"], "scope": "delta"}
        print(json.dumps({"summary": summary, "issues": added, "existing": kept}, ensure_ascii=False))
    else:
        for item in kept:
            if "review" in item:
                print(f'{item["file"]}:{item["line"]} {item["review"]}')
        for item in added:
            print(f'{item["file"]}:{item["line"]} {item["severity"]} {item["rule_id"]} {item["message"]}')
        print(f'本轮 {len(files)} 个文件，新增或变动 {len(added)} 条，错误 {counts["ERROR"]}。'
              f'保留原有诊断 {len(kept)} 条，明细见 --json。')
    return int(bool(counts["ERROR"]))
