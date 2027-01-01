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


def fingerprint(item):
    return digest("\n".join(item[k] for k in ("severity", "rule_id", "message")))


def snapshot(files, issues, compiler):
    result = {}
    for path in files:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        result[str(path)] = {"lines": [digest(s) for s in lines], "findings": []}
    for item in issues:
        path = str(Path(item["file"]).resolve())
        key = fingerprint(item)
        result[path]["findings"].append([item["line"], key])
    return {"compiler": compiler, "files": result}


def compare(before, after, issues):
    if before["compiler"] != after["compiler"] or before["files"].keys() != after["files"].keys():
        raise ValueError("基线文件或编译环境不符，需核对改前证据。")
    existing = Counter()
    for path, current in after["files"].items():
        original = before["files"][path]
        matcher = SequenceMatcher(None, original["lines"], current["lines"], autojunk=False)
        rows = {i + offset + 1: j + offset + 1
                for i, j, count in matcher.get_matching_blocks() for offset in range(count)}
        for line, key in original["findings"]:
            if line in rows:
                existing[path, rows[line], key] += 1

    added, kept = [], []
    for item in issues:
        path = str(Path(item["file"]).resolve())
        key = fingerprint(item)
        entry = (path, item["line"], key)
        if existing[entry]:
            existing[entry] -= 1
            kept.append(item)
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
        for item in added:
            print(f'{item["file"]}:{item["line"]} {item["severity"]} {item["rule_id"]} {item["message"]}')
        print(f'本轮 {len(files)} 个文件，新增或变动 {len(added)} 条，错误 {counts["ERROR"]}。'
              f'保留原有诊断 {len(kept)} 条，明细见 --json。')
    return int(bool(counts["ERROR"]))
