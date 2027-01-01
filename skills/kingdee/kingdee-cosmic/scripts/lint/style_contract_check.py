# -*- coding: utf-8 -*-
"""检查取值语义与规则归属。"""

import re
from typing import List

from . import data_access
from .base import LintIssue, Severity


# Names and call shapes are cues, not proof of runtime types or business meaning.
_PK_NULL = re.compile(r'\b\w*(?:[Ii]d|[Pp]k)\s*(?:==|!=)\s*null\b')
_PK_ZERO = re.compile(r'\b\w*(?:[Ii]d|[Pp]k)\s*==\s*0[Ll]?(?![\w.])')
_PK_GET_NULL = re.compile(r'\.\s*get\s*\(\s*"\w*[Ii]d"\s*\)\s*(?:==|!=)\s*null')
_DECIMAL_PATTERNS = [
    re.compile(r'\.\s*(?:add|subtract|multiply|divide)\s*\(\s*(?:new\s+BigDecimal|BigDecimal\.)'),
    re.compile(r'\.\s*divide\s*\([^)]*RoundingMode'),
    re.compile(r'\.\s*compareTo\s*\(\s*BigDecimal'),
]
_QFILTER_LITERAL = re.compile(r'\bnew\s+QFilter\s*\([^,]+,\s*"[^"\n]*"\s*,')
_LITERAL_OR_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|/\*.*?(?:\*/|$)')


def _live_match(pattern: re.Pattern, raw: str, masked: str) -> bool:
    """Keep offsets while excluding matches starting in literals/inline comments."""
    return any(masked[match.start():match.start() + 1].strip()
               for match in pattern.finditer(raw))


def check_contracts(filepath: str, lineno: int, line: str, raw_code: str) -> List[LintIssue]:
    """Single-line style cues only; do not infer SDK types or rewrite Java code."""
    masked = _LITERAL_OR_COMMENT.sub(lambda match: " " * len(match.group()), raw_code)
    issues: List[LintIssue] = []
    if _live_match(_QFILTER_LITERAL, raw_code, masked):
        issues.append(LintIssue(
            file=filepath, line=lineno, severity=Severity.INFO, rule_id="STYLE-024",
            message="QFilter 使用字符串运算符时，建议核对目标 SDK 的常量与合法取值",
            fix_hint="QCP 提供 String 常量（如 QCP.equals）；确认目标构件支持该运算符后优先复用常量。字面量本身不是错误，也不能仅凭此提示认定任意取值合法",
            source_line=line.strip(),
        ))

    if 'BigDecimalUtils' not in masked and any(p.search(masked) for p in _DECIMAL_PATTERNS):
        issues.append(LintIssue(
            file=filepath, line=lineno, severity=Severity.INFO, rule_id="STYLE-027",
            message="检测到疑似 BigDecimal 运算或比较，工具替换前需核对业务合同",
            fix_hint="保留显式 null 分支、scale、RoundingMode、比较及异常语义；仅在类型与合同等价时复用 BigDecimalUtils，不自动把 null 归零",
            source_line=line.strip(),
        ))

    # Positive/range validation (<= 0, < 1, etc.) is not an empty-PK predicate.
    if not any(name in masked for name in ('isEmptyPk', 'isNotEmptyPk')):
        pk_hit = _PK_NULL.search(masked) or _PK_ZERO.search(masked)
        if pk_hit or _live_match(_PK_GET_NULL, raw_code, masked):
            issues.append(LintIssue(
                file=filepath, line=lineno, severity=Severity.INFO, rule_id="STYLE-026",
                message="主键样式名称的空值比较需按真实类型与业务含义判断",
                fix_hint="先确认主键类型、默认值与空值合同；仅在目标 EntityUtils 类型受支持且语义等价时考虑 isEmptyPk/isNotEmptyPk。查询未命中的 null 判断和正数/范围校验应保留，不机械替换",
                source_line=line.strip(),
            ))
    return issues


_QUALIFIED_TYPE = re.compile(r"(?:[a-z_]\w*\s*\.\s*){2,}([A-Z]\w*)\b")


def check_references(filepath, lines, root):
    """从 Java 语法节点核对导入与校验归属，跳过注释、字符串与包声明。"""
    source = data_access.text(root)
    if "matches" not in source and "static" not in source and not _QUALIFIED_TYPE.search(source):
        return
    patterns = {}
    owners, uses, variables = {}, [], set()
    for node in data_access.walk(root):
        kind = node.type
        if kind == "import_declaration":
            if any(part.type == "static" for part in node.children):
                if any(part.type == "asterisk" for part in node.children):
                    row = node.start_point[0]
                    yield LintIssue(filepath, row + 1, Severity.WARNING, "STYLE-031", "静态通配导入隐藏了调用来源",
                                    "业务方法用所属类调用，尤其是查询、鉴权、加锁和写入。常量和测试 DSL 按项目约定。", lines[row].strip())
                continue
            path = re.sub(r"\s+", "", data_access.text(node)[6:-1])
            if not path.endswith(".*"):
                owners.setdefault(path.split(".")[-1], set()).add(path)
        elif kind in {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}:
            owners.setdefault(data_access.text(node.child_by_field_name("name")), set()).add("")
        elif kind in {"formal_parameter", "variable_declarator", "enhanced_for_statement"}:
            variables.add(data_access.text(node.child_by_field_name("name")))
        elif kind == "method_invocation" and data_access.text(node.child_by_field_name("name")) == "matches":
            receiver, _, args = data_access.call_parts(node)
            if receiver and len(args) == 1 and args[0].type == "string_literal":
                owner = node.parent
                while owner and owner.type not in {"method_declaration", "constructor_declaration"}:
                    owner = owner.parent
                if owner:
                    patterns.setdefault(args[0].text, []).append((owner.start_byte, node.start_point[0]))
        elif kind in {"scoped_type_identifier", "field_access", "scoped_identifier"}:
            if node.parent.type == kind or (kind == "scoped_identifier" and
                    node.parent.type not in {"annotation", "marker_annotation"}):
                continue
            match = _QUALIFIED_TYPE.match(data_access.text(node))
            if not match:
                continue
            short, path = match[1], re.sub(r"\s+", "", match[0])
            if (kind == "field_access" and short.isupper() and match.end() == len(data_access.text(node))
                    and node.parent.type not in {"method_invocation", "method_reference"}):
                continue
            uses.append((node, short, path))
            owners.setdefault(short, set()).add(path)

    for node, short, path in uses:
        if len(owners[short]) > 1 or (node.type == "field_access" and path.split(".")[0] in variables):
            continue
        row = node.start_point[0]
        yield LintIssue(filepath, row + 1, Severity.WARNING, "STYLE-030", f"代码中直接引用全类名 {path}",
                        f"用短类名 {short}，按需显式 import。保留同名冲突所需的限定。", lines[row].strip())

    for sites in patterns.values():
        if len({owner for owner, _ in sites}) > 1:
            row = sites[0][1]
            yield LintIssue(filepath, row + 1, Severity.WARNING, "STYLE-032",
                            "多个方法使用相同匹配表达式，行号 " + ", ".join(str(i + 1) for _, i in sites),
                            "核对规则归属。相同规则在原职责处维护一份，保留各入口的触发时机和空值处理。",
                            lines[row].strip())


def check_layout(filepath, lines, root):
    """只检查语法节点，区分成员、局部变量、注释、初始化表达式和循环头。"""
    fields = {"field_declaration", "constant_declaration"}
    comments = {"block_comment", "line_comment"}

    def issue(node, rule, message, hint):
        row = node.start_point[0]
        return LintIssue(filepath, row + 1, Severity.WARNING, rule, message, hint, lines[row].strip())

    for node in data_access.walk(root):
        if node.type in fields:
            variables = node.children_by_field_name("declarator")
            if len(variables) > 1:
                yield issue(node, "STYLE-035", "多个字段共用声明", "每个常量或成员变量单独声明并说明用途。")
            first = node
            prev = node.prev_named_sibling
            notes = []
            while prev and prev.type in comments and prev.end_point[0] + 1 == first.start_point[0]:
                older = prev.prev_named_sibling
                if older and older.end_point[0] == prev.start_point[0]:
                    prev = older  # 上一字段的行尾注释不能替代独立说明或空行。
                    break
                notes.append(data_access.text(prev))
                first, prev = prev, older
            note = " ".join(re.findall(r"\w+", " ".join(reversed(notes))))
            names = {data_access.text(v.child_by_field_name("name")) for v in variables}
            codes = {data_access.text(v.child_by_field_name("value")) for v in variables}
            if (not note or note in names or note.lower() in {"todo", "fixme"}
                    or (re.fullmatch(r"[A-Za-z_]\w*", note) and f'"{note}"' in codes)):
                yield issue(node, "STYLE-036", "字段缺少独立的用途说明", "在字段或注解上方写明业务含义，按需说明来源、取值或有效期。")
            if prev and prev.type in fields and first.start_point[0] <= prev.end_point[0] + 1:
                yield issue(node, "STYLE-037", "相邻字段之间缺少空行", "在下一项字段注释之前留一个空行。")
        elif node.type in {"block", "constructor_body", "switch_block_statement_group"}:
            previous = None
            for statement in node.named_children:
                if statement.type in comments or statement.type == "switch_label":
                    continue
                if previous and previous.end_point[0] == statement.start_point[0]:
                    yield issue(statement, "STYLE-039", "同一行有多条语句", "同一代码块中的独立语句分行书写。")
                previous = statement
        elif node.type in {"method_declaration", "constructor_declaration", "compact_constructor_declaration"}:
            body = node.child_by_field_name("body")
            if body and body.named_child_count and (
                    body.named_children[0].start_point[0] == body.start_point[0]
                    or lines[body.end_point[0]].strip() != "}"):
                yield issue(node, "STYLE-038", "方法体或结束花括号未独立换行", "非空方法体另起一行，结束花括号独占一行。")
        elif node.type == "annotation" and data_access.text(node.child_by_field_name("name")) in {
                "SuppressWarnings", "java.lang.SuppressWarnings"}:
            if any(n.type == "string_literal" and n.text in {b'"deprecation"', b'"removal"'}
                   for n in data_access.walk(node)):
                yield issue(node, "STYLE-040", "显式压制了弃用或待移除警告", "移除压制，核对实际重载及替代 API 的行为。")
