# -*- coding: utf-8 -*-
"""提醒复核回调依据（VERIFY-*，仅严格模式）。"""

import re
from typing import List

from .base import LintIssue, Severity


OVERRIDE_PATTERN = re.compile(r"@Override")
VERIFY_PATTERN = re.compile(r"//\s*验证来源:")


def check(filepath: str, lines: List[str]) -> List[LintIssue]:
    """提示复核没有现成验证依据的回调，仅作 C 层建议。"""
    issues: List[LintIssue] = []

    for i, line in enumerate(lines):
        if OVERRIDE_PATTERN.search(line):
            # 检查上方 15 行内是否有验证来源注释（兼容被 JavaDoc 隔开的场景）
            has_verify = False
            for j in range(max(0, i - 15), i):
                if VERIFY_PATTERN.search(lines[j]):
                    has_verify = True
                    break
            if not has_verify:
                issues.append(LintIssue(
                    file=filepath, line=i + 1,
                    severity=Severity.INFO,
                    rule_id="VERIFY-001",
                    message="请核对关键回调的目标 SDK 依据",
                    fix_hint="在交付记录中列明核实依据，源码仅说明影响业务的回调约束。",
                    source_line=line.strip(),
                ))

    return issues