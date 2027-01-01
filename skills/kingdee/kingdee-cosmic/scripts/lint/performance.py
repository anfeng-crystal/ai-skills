"""Compare recorded business output and measurements from two equivalent runs."""

import csv
import json
import math
from itertools import zip_longest
from pathlib import Path
from statistics import median

from .base import LintIssue, Severity


def unique_fields(pairs):
    # json.loads otherwise silently replaces earlier scenarios or measurements.
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("JSON 包含重名字段或场景，请分别命名后复核实测记录")
    return fields


def read_run(path):
    run = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_fields)
    context, scenarios = run["context"], run["scenarios"]
    if not isinstance(context, dict) or not all(
        isinstance(context.get(key), str) and context[key].strip()
        for key in ("environment", "scope", "dataset")
    ):
        raise ValueError("context 需给出 environment、scope、dataset")
    limits = context.get("sql_limits")
    if limits is None or limits == {}:
        context.pop("sql_limits", None)
    elif (not isinstance(limits, dict) or not limits.keys() <= {"ksql_length", "length", "parameters", "value_length"}
          or any(type(n) is not int or n <= 0 for n in limits.values())):
        raise ValueError("sql_limits 只接受目标环境已确认的 ksql_length、length、parameters、value_length 正整数上限")
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("scenarios 需要至少一个实测场景")
    for name, case in scenarios.items():
        if case["metric"] not in {"calls", "rows_read", "elapsed_ms"}:
            raise ValueError(f"{name} 的 metric 应为 calls、rows_read 或 elapsed_ms")
        samples = case["samples"]
        if not isinstance(samples, list) or not samples or not all(
            type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in samples
        ):
            raise ValueError(f"{name} 的 samples 需要非负有限实测值")
        case["result"] = path.parent / case["result"]
        if not case["result"].is_file():
            raise ValueError(f"{name} 缺少 result 指定的 CSV")
    return context, scenarios


def compare(before_path, after_path):
    issues = []

    def issue(message):
        return LintIssue(str(after_path), 1, Severity.ERROR, "PERF-001", message,
                         "核对相同口径的实测记录、业务输出和性能目标。")

    try:
        context, baseline = read_run(Path(before_path))
        other_context, candidate = read_run(Path(after_path))
        if context != other_context or baseline.keys() != candidate.keys():
            return [issue("环境、数据范围或场景集合不一致")]
        improved = False
        for name, old in baseline.items():
            new = candidate[name]
            # One oversized statement fails the query even if median latency improved.
            peaks = new.get("sql_max")
            for key, limit in context.get("sql_limits", {}).items():
                stage = "转译入口 KSQL" if key == "ksql_length" else "转译后 SQL"
                measured = peaks.get(key) if isinstance(peaks, dict) else None
                if type(measured) is not int or measured < 0:
                    issues.append(issue(f"{name} 缺少有效的{stage}峰值 sql_max.{key}"))
                elif measured > limit:
                    issues.append(issue(f"{name} {stage} 超限，{key} 峰值 {measured} > {limit}"))
            if old["metric"] != new["metric"]:
                issues.append(issue(f"{name} 的指标或单位不一致"))
                continue
            if old["result"].samefile(new["result"]):
                issues.append(issue(f"{name} 的两份记录引用同一结果文件，需要分别采集"))
                continue
            with old["result"].open(encoding="utf-8-sig", newline="") as left, \
                 new["result"].open(encoding="utf-8-sig", newline="") as right:
                rows = zip_longest(csv.reader(left, strict=True), csv.reader(right, strict=True))
                number = 0
                for number, (a, b) in enumerate(rows, 1):
                    if a != b:
                        issues.append(issue(f"{name} 业务输出第 {number} 行有差异"))
                        break
                    if number == 1 and not any(field.strip() for field in a):
                        issues.append(issue(f"{name} CSV 表头全为空白，请核对两次导出"))
                        break
                else:
                    if number == 0:
                        issues.append(issue(f"{name} CSV 至少需要表头"))
            previous, current = median(old["samples"]), median(new["samples"])
            improved |= current < previous
            if current > previous:
                issues.append(issue(f"{name} 的 {old['metric']} 中位数从 {previous} 增至 {current}"))
        if not improved:
            issues.append(issue("各场景均未测得指标改善"))
        return issues
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        return [issue(f"实测证据无效或无法读取（{error}）")]
