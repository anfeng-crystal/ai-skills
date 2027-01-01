#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cosmic-post-lint.py — 苍穹代码生成后自动校验脚本

依次调用 lint/ 子模块执行各类检查，汇总输出报告。

用法:
    python3 cosmic-post-lint.py <file_or_directory> [--fix-hint] [--json] [--strict]

示例:
    python3 cosmic-post-lint.py ./src/main/java/
    python3 cosmic-post-lint.py MyPlugin.java --fix-hint
    python3 cosmic-post-lint.py ./src/ --json --strict
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Set

from lint.base import Severity, LintIssue, LintReport
from lint import data_access, performance, hal_check, scene_check, style_check, resource_check, verify_check, api_check

SCRIPT_DIR = Path(__file__).resolve().parent

# ──────────────────────────────────────────────
# 检查器注册表
# ──────────────────────────────────────────────

# 每个检查器必须暴露 check(filepath, lines) -> List[LintIssue]
# 新增检查器只需:  1) 在 lint/ 下新建 xxx_check.py  2) 在此列表注册
CHECKERS = [
    {"name": "幻觉检查",   "module": hal_check,      "always": True},
    {"name": "场景错配",   "module": scene_check,    "always": True},
    {"name": "编码偏好",   "module": style_check,    "always": True},
    {"name": "资源管理",   "module": resource_check,  "always": True},
    {"name": "验证注释",   "module": verify_check,    "always": False},  # 仅 --strict 模式
    {"name": "API 校验",  "module": api_check,       "always": True},
]

# A 层硬约束：从 references/rules/a-layer-rules.json 加载（单一可信源），
# 以保证 lint 行为与 references/rules/constraints.md、references/rules/post-check.md 的口径一致。
def _load_a_layer_rule_ids() -> Set[str]:
    """从 references/rules/a-layer-rules.json 加载 A 层规则 ID 集合。"""
    json_path = SCRIPT_DIR.parent / "references" / "rules" / "a-layer-rules.json"
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return set(data.get("a_layer_rule_ids", []))
    except (FileNotFoundError, json.JSONDecodeError, OSError) as e:
        print(f"⚠️  无法加载 A 层规则配置 ({json_path}): {e}", file=sys.stderr)
        return set()

A_LAYER_RULE_IDS = _load_a_layer_rule_ids()


def get_rule_layer(rule_id: str) -> str:
    """根据规则 ID 推断当前问题属于 A/B/C 哪一层。"""
    if rule_id.startswith("VERIFY-"):
        return "C"
    if rule_id.startswith(("HAL-", "API-", "PERF-")) or rule_id in A_LAYER_RULE_IDS:
        return "A"
    return "B"


# ──────────────────────────────────────────────
# 文件扫描
# ──────────────────────────────────────────────

def collect_source_files(path: str) -> List[str]:
    target = Path(path)
    extensions = {".java", ".ts", ".js"}
    if target.is_file():
        return [str(target)] if target.suffix in extensions and not target.name.endswith(".d.ts") else []
    files = []
    for directory, dirs, names in os.walk(target):
        dirs[:] = [d for d in dirs if d not in {".git", ".gradle", "node_modules", "dist", "build", "target"}]
        for name in names:
            source = Path(directory) / name
            if source.suffix not in extensions or name.endswith(".d.ts"):
                continue
            if source.suffix != ".java":
                try:
                    # A mixed project can also contain client-side scripts.
                    content = source.read_bytes()
                    if not re.search(rb"@cosmic/|kd\.bos\.|\b(?:QFilter|DBRoute|(?:Query|Save|Operation|BusinessData)ServiceHelper)\b|\bDB\s*\.\s*(?:query|update|execute)", content):
                        continue
                except OSError:
                    pass  # check_file returns a located error.
            files.append(str(source))
    return sorted(files)


# ──────────────────────────────────────────────
# 核心编排
# ──────────────────────────────────────────────

def check_file(filepath: str, strict: bool = False) -> List[LintIssue]:
    """Java 执行平台检查，服务端 KingScript 共用数据访问检查。"""
    try:
        lines = Path(filepath).read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError) as error:
        return [LintIssue(filepath, 1, Severity.ERROR, "DATA-PARSE", str(error), "检查文件编码及读取权限。")]
    if Path(filepath).suffix in {".ts", ".js"}:
        return data_access.check_script(filepath, lines)

    issues: List[LintIssue] = []
    for checker in CHECKERS:
        if not checker["always"] and not strict:
            continue
        issues.extend(checker["module"].check(filepath, lines))

    for issue in issues:
        if issue.rule_id in A_LAYER_RULE_IDS or (strict and issue.rule_id == "STYLE-030"):
            issue.severity = Severity.ERROR

    return issues


# ──────────────────────────────────────────────
# 报告输出
# ──────────────────────────────────────────────

RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
GREEN = "\033[92m"
GRAY = "\033[90m"
BOLD = "\033[1m"
RESET = "\033[0m"

SEVERITY_COLORS = {
    Severity.ERROR: RED,
    Severity.WARNING: YELLOW,
    Severity.INFO: CYAN,
}

SEVERITY_ICONS = {
    Severity.ERROR: "❌",
    Severity.WARNING: "⚠️ ",
    Severity.INFO: "💡",
}


def print_report(report: LintReport, show_fix_hint: bool = False):
    """终端友好格式输出"""
    if not report.issues:
        print(f"\n{GREEN}{BOLD}✅ 静态检查未命中规则，共扫描 {report.total_files} 个文件。可维护性需结合改动复核。{RESET}\n")
        return

    by_file: dict[str, List[LintIssue]] = {}
    for issue in report.issues:
        by_file.setdefault(issue.file, []).append(issue)

    print(f"\n{BOLD}{'═' * 60}{RESET}")
    print(f"{BOLD}  苍穹代码校验报告{RESET}")
    print(f"{BOLD}{'═' * 60}{RESET}\n")

    for filepath, file_issues in by_file.items():
        rel = os.path.relpath(filepath)
        print(f"  {BOLD}📄 {rel}{RESET}")
        for issue in sorted(file_issues, key=lambda x: x.line):
            color = SEVERITY_COLORS[issue.severity]
            icon = SEVERITY_ICONS[issue.severity]
            layer = get_rule_layer(issue.rule_id)
            print(f"    {color}{icon} L{issue.line:>4d} [{layer}/{issue.rule_id}]{RESET} {issue.message}")
            if issue.source_line:
                print(f"         {GRAY}> {issue.source_line}{RESET}")
            if show_fix_hint and issue.fix_hint:
                print(f"         {GREEN}💊 修复: {issue.fix_hint}{RESET}")
        print()

    print(f"  {BOLD}{'─' * 50}{RESET}")
    print(f"  📊 扫描文件: {report.total_files}   "
          f"总问题: {report.total_issues}   "
          f"{RED}ERROR: {report.errors}{RESET}   "
          f"{YELLOW}WARNING: {report.warnings}{RESET}   "
          f"{CYAN}INFO: {report.infos}{RESET}")

    if report.errors > 0:
        print(f"\n  {RED}{BOLD}🚫 发现 {report.errors} 个错误，请修复后再提交。{RESET}\n")
    elif report.warnings > 0:
        print(f"\n  {YELLOW}{BOLD}⚠️  发现 {report.warnings} 个警告，建议修复。{RESET}\n")
    else:
        print(f"\n  {GREEN}{BOLD}✅ 静态检查仅有提示，可维护性需结合改动复核。{RESET}\n")


def print_json_report(report: LintReport):
    """JSON 格式输出（适合 CI/CD 集成）"""
    output = {
        "summary": {
            "total_files": report.total_files,
            "total_issues": report.total_issues,
            "errors": report.errors,
            "warnings": report.warnings,
            "infos": report.infos,
            "passed": report.errors == 0,
        },
        "issues": [
            {
                "file": os.path.relpath(i.file),
                "line": i.line,
                "severity": i.severity.value,
                "layer": get_rule_layer(i.rule_id),
                "rule_id": i.rule_id,
                "message": i.message,
                "fix_hint": i.fix_hint,
                "source_line": i.source_line,
            }
            for i in report.issues
        ],
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


# ──────────────────────────────────────────────
# 入口
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="苍穹代码生成后自动校验脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
检查模块:
  lint/hal_check.py       幻觉检查 (HAL-*)
  lint/scene_check.py     场景错配 (SCENE-*)
  lint/style_check.py     编码偏好 (STYLE-*)
  lint/resource_check.py  资源管理 (RESOURCE-*)
  lint/api_check.py       API 知识库校验 (API-*)
  lint/verify_check.py    验证注释治理 (VERIFY-*, C 层，仅 --strict)

扩展方式:
  1. 在 lint/ 下新建 xxx_check.py，暴露 check(filepath, lines) 函数
  2. 在 cosmic-post-lint.py 的 CHECKERS 列表中注册
        """,
    )
    parser.add_argument("path", help="要检查的 Java、服务端 KingScript 文件或源码目录")
    parser.add_argument("--fix-hint", action="store_true", help="显示修复建议")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式（适合 CI）")
    parser.add_argument("--strict", action="store_true",
                        help="交付检查，代码中直接使用全类名报错，并提示验证来源")
    parser.add_argument("--min-severity", choices=["error", "warning", "info"],
                        default="info", help="最低报告级别 (默认: info)")

    parser.add_argument("--compare-performance", nargs=2, metavar=("BEFORE.json", "AFTER.json"),
                        help="优化验收。核对口径、结果 CSV、指标中位数和已声明的 SQL 上限")
    args = parser.parse_args()

    severity_filter = {
        "error": {Severity.ERROR},
        "warning": {Severity.ERROR, Severity.WARNING},
        "info": {Severity.ERROR, Severity.WARNING, Severity.INFO},
    }[args.min_severity]

    files = collect_source_files(args.path)
    report = LintReport(total_files=len(files))
    if not files:
        report.add(LintIssue(args.path, 1, Severity.ERROR, "DATA-PARSE", "未找到 Java 或 KingScript 源文件"))

    for filepath in files:
        try:
            issues = check_file(filepath, strict=args.strict)
        except ModuleNotFoundError as error:
            report.add(LintIssue(filepath, 1, Severity.ERROR, "DATA-DEPENDENCY",
                                 f"当前 Python 缺少 {error.name}，未完成检查",
                                 f'在隔离环境执行 python -m pip install -r "{SCRIPT_DIR.parent / "requirements.txt"}" 后复跑。'))
            break
        for issue in issues:
            if issue.severity in severity_filter:
                report.add(issue)

    if args.compare_performance:
        for issue in performance.compare(*args.compare_performance):
            report.add(issue)

    if args.json:
        print_json_report(report)
    else:
        print_report(report, show_fix_hint=args.fix_hint)

    sys.exit(1 if report.errors > 0 else 0)


if __name__ == "__main__":
    main()
