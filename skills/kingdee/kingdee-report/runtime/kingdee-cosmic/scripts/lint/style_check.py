# -*- coding: utf-8 -*-
"""编码偏好检查 (STYLE-*) — 来源: coding-preferences.md"""

import re
from typing import List

from . import data_access
from .style_contract_check import check_layout, check_contracts, check_references

from .base import (
    LintIssue,
    Severity,
    analyze_java_context,
    analyze_plugin_context,
    classify_lines,
    code_for_structure,
    looks_like_loop_header,
    parse_java,
    strip_line_comment,
)


# 编码偏好规则列表
STYLE_RULES = [
    {
        "pattern": r"\bStringUtils\s*\.\s*(isBlank|isNotBlank|isEmpty|isNotEmpty|equals)\b",
        "rule_id": "STYLE-001",
        "severity": Severity.INFO,
        "message": "核对项目已有字符串工具的语义",
        "fix_hint": "区分空串、纯空白和相等比较，只有语义一致时才复用现有工具",
    },
    {
        "pattern": r"(?:!=\s*null\s*&&\s*!\w+\.isEmpty\(\))|(?:==\s*null\s*\|\|\s*\w+\.isEmpty\(\))",
        "rule_id": "STYLE-002",
        "severity": Severity.INFO,
        "message": "局部判空可保留",
        "fix_hint": "只复用已有且语义等价的方法，不为简单判空新增封装或改变空白处理",
    },
    {
        "pattern": r"\bOperationServiceHelper\s*\.\s*(save|submit|audit)\b",
        "rule_id": "STYLE-003",
        "severity": Severity.WARNING,
        "message": "核对操作结果与失败处理",
        "fix_hint": "核对逐单失败、事务和消息。已有等价操作入口时复用，否则直接处理公开 API 的返回值",
    },
    {
        "pattern": r"new\s+PushArgs\s*\(",
        "rule_id": "STYLE-004",
        "severity": Severity.WARNING,
        "message": "核对下推参数和转换规则",
        "fix_hint": "沿用同一转换的已有调用。无匹配封装时按公开 API 构造 PushArgs",
    },
    {
        "pattern": r"new\s+DrawArgs\s*\(",
        "rule_id": "STYLE-005",
        "severity": Severity.WARNING,
        "message": "核对选单参数和转换规则",
        "fix_hint": "沿用同一转换的已有调用。无匹配封装时按公开 API 构造 DrawArgs",
    },
    {
        "pattern": r"\.\s*get\(\s*\"[\w]+\.[\w.]+\"",
        "rule_id": "STYLE-006",
        "severity": Severity.WARNING,
        "message": "核对关联取值路径和空值语义",
        "fix_hint": "先区分带点的投影别名与层级属性。中间对象可空时沿用已有安全取值或直接判空",
    },
    {
        "pattern": r"\bAttachmentServiceHelper\s*\.",
        "rule_id": "STYLE-007",
        "severity": Severity.WARNING,
        "message": "核对附件权限、归属和清理时机",
        "fix_hint": "核对同类附件的现有处理。没有等价实现时保留公开 API，不另建转发类",
    },
    {
        "pattern": r"\bQueryServiceHelper\s*\.\s*queryOne\s*\([^)]*\)\s*(?:!=|==)\s*null",
        "rule_id": "STYLE-008",
        "severity": Severity.WARNING,
        "message": "判断数据是否存在时，优先使用 QueryServiceHelper.exists(...)",
        "fix_hint": "将 queryOne(...) != null / == null 改为 QueryServiceHelper.exists(...)",
    },
    {
        "pattern": r"\bprintStackTrace\s*\(",
        "rule_id": "STYLE-009",
        "severity": Severity.ERROR,
        "message": "不要直接调用 printStackTrace()，应使用统一日志框架",
        "fix_hint": "改为 logger.error(\"错误分析描述\", e) 或插件内的 log.error(...)",
    },
    {
        "pattern": r"\bthrow\s+new\s+(?:(?:java\.lang\.)?RuntimeException|(?:java\.lang\.)?IllegalArgumentException|(?:java\.lang\.)?IllegalStateException)\b",
        "rule_id": "STYLE-018",
        "severity": Severity.WARNING,
        "message": "此异常类型需结合语义核对；平台业务异常推荐使用 KDException 体系",
        "fix_hint": "先区分业务拒绝与程序参数/状态错误；业务异常可用 KDBizException 或合适的 KDException 子类，通用参数错误保留既有合同；包装异常保留原始 cause，不要机械替换",
    },
    {
        "pattern": r"\bnew\s+Thread\s*\(",
        "rule_id": "STYLE-019",
        "severity": Severity.WARNING,
        "message": "禁止直接 new Thread()，绕开了平台线程池的统一监控与资源回收",
        "fix_hint": "使用 kd.bos.threads.ThreadPools.newXxx() 或 ThreadPools.executeOnceXxx()",
    },
    {
        "pattern": r"\bExecutors\s*\.\s*(newFixedThreadPool|newCachedThreadPool|newSingleThreadExecutor|newScheduledThreadPool)\b",
        "rule_id": "STYLE-020",
        "severity": Severity.WARNING,
        "message": "禁止直接使用 JDK Executors 创建线程池，无法遵守平台线程治理约束",
        "fix_hint": "使用 kd.bos.threads.ThreadPools.newXxx() 或 ThreadPools.executeOnceXxx()",
    },
    {
        "pattern": r"\bSerializationUtils\s*\.\s*toJsonString\s*\([^)]*\b(args|e|event|evt|dataEntity|dataEntities|view)\b",
        "rule_id": "STYLE-021",
        "severity": Severity.WARNING,
        "message": "不要对页面对象/事件对象/数据对象整包 JSON 序列化打印，成本高且可能打印大对象",
        "fix_hint": "只按需提取关键字段打印，如 log.info(\"billNo={}\", data.getString(\"billno\"))",
    },
    {
        "pattern": r"\bBusinessDataServiceHelper\s*\.\s*load\s*\([^,]+,\s*(?:EntityUtils\.getMainEntityType|BusinessDataServiceHelper\.newDynamicObject|EntityMetadataCache\.getDataEntityType)",
        "rule_id": "STYLE-025",
        "severity": Severity.WARNING,
        "message": "加载实体时应指定必要字段，避免全量加载",
        "fix_hint": "使用 BusinessDataServiceHelper.load(entityName, selectFields, filters) 指定查询字段",
    },
]

SQL_DIALECT_PATTERN = re.compile(
    r'"[^"]*\b(select|insert|update|delete)\b[^"]*\b(limit|rownum|nvl|isnull|ifnull|top\s+\d+)\b[^"]*"',
    re.IGNORECASE,
)
CHINESE_CONCAT_PATTERN = re.compile(
    r'("[^"]*[\u4e00-\u9fff][^"]*"\s*\+)|(\+\s*"[^"]*[\u4e00-\u9fff][^"]*")'
)
LOOP_UPDATE_VIEW_PATTERN = re.compile(r"\bupdateView\s*\(")
LOOP_REDIS_PATTERN = re.compile(r"\b(RedisTemplate|StringRedisTemplate|Jedis|Redisson|redisTemplate|redisClient)\b")
LOOP_ORM_CREATE_PATTERN = re.compile(r"\bORM\s*\.\s*create\s*\(")
LOOP_DISPATCH_PATTERN = re.compile(r"\bDispatchServiceHelper\s*\.\s*invoke\w*\s*\(")
QUERY_RESULT_DECL_PATTERN = re.compile(
    r"\b(?:DynamicObjectCollection|var)\s+([A-Za-z_]\w*)\s*=\s*QueryServiceHelper\s*\.\s*query\b"
)
QUERY_RESULT_HELPER_DECL_PATTERN = re.compile(
    r"\b(?:DynamicObjectCollection|var)\s+([A-Za-z_]\w*)\s*=\s*QueryServiceHelper\b"
)
QUERY_RESULT_METHOD_PATTERN = re.compile(r"\.\s*query\b")
QUERY_RESULT_GET_ALIAS_PATTERN = re.compile(
    r"\b(?:DynamicObject|var)\s+([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\s*\.\s*get\s*\("
)
ENHANCED_FOR_PATTERN = re.compile(
    r"\bfor\s*\(\s*(?:final\s+)?(?:DynamicObject|var)\s+([A-Za-z_]\w*)\s*:\s*([A-Za-z_]\w*)\s*\)"
)
SAVE_SERVICE_PATTERN = re.compile(r"\bSaveServiceHelper\s*\.\s*(save|update)\s*\(")


_SCOPE_FILTERS = {"removeAll", "retainAll", "removeIf"}
_MAP_WRITES = {"put", "putIfAbsent", "merge"}
# 两种不同的 Map 写法至少包含一种非 put 操作。普通文件无需再遍历一次语法树。
_REVIEW_MARKERS = tuple(name.encode() for name in _SCOPE_FILTERS | (_MAP_WRITES - {"put"}))


def _direct_call(statement, *, allow_return=False):
    """只认单条直接调用，不跨条件、赋值或回调推断执行顺序。"""
    if statement is not None and statement.type == "block":
        body = [n for n in statement.named_children if "comment" not in n.type]
        statement = body[0] if len(body) == 1 else None
    if statement is None or (statement.type != "expression_statement" and
                             not (allow_return and statement.type == "return_statement")):
        return "", "", []
    call = next((c for c in statement.named_children if "comment" not in c.type), None)
    if call is None or call.type != "method_invocation":
        return "", "", []
    return data_access.call_parts(call)


def _narrowed_arguments(block):
    """同一个实参在前后两次调用中指代的范围可能不同。"""
    statements = [n for n in block.named_children if "comment" not in n.type]
    for before, change, after in zip(statements, statements[1:], statements[2:]):
        target, operation, _ = _direct_call(change)
        if not target.isidentifier() or operation not in _SCOPE_FILTERS:
            continue
        receiver, method, first = _direct_call(before)
        next_receiver, next_method, second = _direct_call(after)
        if (receiver, method, len(first)) != (next_receiver, next_method, len(second)):
            continue
        if any(data_access.text(a) == target == data_access.text(b) for a, b in zip(first, second)):
            yield change, "STYLE-028", f"两次调用 {method} 之间用 {operation} 原地筛选 {target}", (
                "区分原始范围和待处理子集。若本来就是逐步消费的集合，核对命名、所有权和后续用途。")


def _method_nodes(node):
    """嵌套类和回调另有执行边界，不能将其中的查询归给外层方法。"""
    if node.type in {"class_body", "lambda_expression"}:
        return
    yield node
    for child in node.named_children:
        yield from _method_nodes(child)


def _mixed_result_writes(method, imports):
    """定位一个查询方法在不同分支中对同一输出参数采用不同写法的情形。"""
    body = method.child_by_field_name("body")
    if body is None:
        return
    params = method.child_by_field_name("parameters")
    outputs = set()
    for param in params.named_children:
        param_type = data_access.text(param.child_by_field_name("type"))
        if param_type.partition("<")[0].strip() in {"Map", "java.util.Map"}:
            outputs.add(data_access.text(param.child_by_field_name("name")))
    if not outputs:
        return
    branches = []
    reads = False
    for node in _method_nodes(body):
        if node.type == "if_statement" and node.child_by_field_name("alternative"):
            branches.append(node)
        if not reads and node.type == "method_invocation":
            receiver, name, _ = data_access.call_parts(node)
            owner = data_access.qualified_owner(receiver, name, *imports)
            reads = name in data_access.READS.get(owner, ())
    if not reads:
        return
    for branch in branches:
        target, left, left_args = _direct_call(branch.child_by_field_name("consequence"))
        other, right, right_args = _direct_call(branch.child_by_field_name("alternative"))
        if target != other or target not in outputs or left == right:
            continue
        if not left_args or not right_args or data_access.text(left_args[0]) != data_access.text(right_args[0]):
            continue
        if {left, right} <= _MAP_WRITES:
            yield branch, "STYLE-029", f"查询方法向参数 {target} 的同一键写入时，分别用了 {left} 和 {right}", (
                "核对调用处能否看出覆盖、保留或合并的规则。独立变化的规则分开表达，复用相同的取数逻辑。")


def _modifiers(node):
    return {token.type for child in node.named_children if child.type == "modifiers" for token in child.children}


def _static_members(declaration):
    """只标出直接转发或可改写的状态，回调、校验器和纯计算按实际职责判断。"""
    nested = "static" in _modifiers(declaration)
    writable = []
    for member in declaration.child_by_field_name("body").named_children:
        if member.type not in {"method_declaration", "field_declaration"}:
            continue
        flags = _modifiers(member)
        if member.type == "field_declaration":
            if "final" not in flags and ("static" in flags or (nested and "private" not in flags)):
                writable.append(member)
            continue
        if "static" not in flags:
            continue
        target, name, args = _direct_call(member.child_by_field_name("body"), allow_return=True)
        if not target.isidentifier():
            continue
        params = member.child_by_field_name("parameters").named_children
        names = [data_access.text(p.child_by_field_name("name")) for p in params if p.type == "formal_parameter"]
        if target not in names and names == [data_access.text(a) for a in args]:
            yield member, "STYLE-033", f"静态方法原样转发给 {target}.{name}", (
                "核对是否已有入口。无适配且不承担公共契约的转发层应删除，保留必要的挂载及兼容入口。")

    if writable:
        rows = ", ".join(str(field.start_point[0] + 1) for field in writable)
        yield writable[0], "STYLE-034", f"可改写的静态字段或静态内部类对外暴露的可写字段，行号 {rows}", (
            "核对写入位置及生命周期。跨请求不得共享业务状态，已有类型可表达时不再建内部模型。")


def _check_readability(filepath, lines, tree):
    if tree.root_node.has_error:
        return
    yield from check_layout(filepath, lines, tree.root_node)
    yield from check_references(filepath, lines, tree.root_node)
    source = tree.root_node.text
    if b"static" not in source and not any(marker in source for marker in _REVIEW_MARKERS):
        return
    imports = data_access.imports(tree.root_node)
    for node in data_access.walk(tree.root_node):
        if node.type == "block":
            findings = _narrowed_arguments(node)
        elif node.type == "class_declaration":
            findings = _static_members(node)
        elif node.type == "method_declaration":
            findings = _mixed_result_writes(node, imports)
        else:
            continue
        for site, rule, message, hint in findings:
            row = site.start_point[0]
            yield LintIssue(filepath, row + 1, Severity.WARNING, rule, message, hint, lines[row].strip())


def check(filepath: str, lines: List[str]) -> List[LintIssue]:
    """执行编码偏好检查，返回问题列表。"""
    issues: List[LintIssue] = []
    tree, _ = parse_java(lines)
    _, loop_context = analyze_java_context(lines, tree)
    issues.extend(data_access.check_tree(filepath, lines, tree))
    issues.extend(_check_readability(filepath, lines, tree))
    plugin_context = analyze_plugin_context(lines)
    skip_lines = classify_lines(lines)
    query_result_vars: dict[str, int] = {}
    query_result_entity_vars: dict[str, int] = {}
    active_query_loop_vars: dict[str, int] = {}
    single_line_query_loop_vars: dict[str, int] = {}
    brace_depth = 0

    for i, line in enumerate(lines):
        lineno = i + 1
        code_line = code_for_structure(line)
        raw_code_line = strip_line_comment(line)
        prev_code_line = code_for_structure(lines[i - 1]) if i > 0 else ""
        current_depth = brace_depth
        active_query_loop_vars = {
            var_name: depth
            for var_name, depth in active_query_loop_vars.items()
            if current_depth >= depth
        }
        single_line_query_loop_vars = {
            var_name: target_line
            for var_name, target_line in single_line_query_loop_vars.items()
            if lineno <= target_line
        }

        decl_match = QUERY_RESULT_DECL_PATTERN.search(code_line)
        if decl_match:
            query_result_vars.setdefault(decl_match.group(1), lineno)
        elif QUERY_RESULT_METHOD_PATTERN.search(code_line):
            helper_decl_match = QUERY_RESULT_HELPER_DECL_PATTERN.search(prev_code_line)
            if helper_decl_match:
                query_result_vars.setdefault(helper_decl_match.group(1), lineno - 1)

        alias_match = QUERY_RESULT_GET_ALIAS_PATTERN.search(code_line)
        if alias_match and alias_match.group(2) in query_result_vars:
            query_result_entity_vars.setdefault(alias_match.group(1), query_result_vars[alias_match.group(2)])

        for_match = ENHANCED_FOR_PATTERN.search(code_line)
        if for_match and for_match.group(2) in query_result_vars:
            loop_var = for_match.group(1)
            if re.search(rf"\b{re.escape(loop_var)}\s*\.\s*set\s*\(", code_line):
                query_result_entity_vars.setdefault(loop_var, query_result_vars[for_match.group(2)])
            elif "{" in code_line:
                active_query_loop_vars[loop_var] = current_depth + 1
            else:
                single_line_query_loop_vars[loop_var] = lineno + 1

        if skip_lines[i]:
            brace_depth += code_line.count("{") - code_line.count("}")
            continue

        loop_line = loop_context[i] or looks_like_loop_header(line)
        for rule in STYLE_RULES:
            exclude = rule.get("exclude_pattern")
            match_source = raw_code_line if rule["rule_id"] == "STYLE-006" else code_line
            if exclude and re.search(exclude, match_source):
                continue
            if re.search(rule["pattern"], match_source):
                issues.append(LintIssue(
                    file=filepath, line=lineno,
                    severity=rule["severity"],
                    rule_id=rule["rule_id"],
                    message=rule["message"],
                    fix_hint=rule["fix_hint"],
                    source_line=line.strip(),
                ))

        if plugin_context[i] == "op" and re.search(r"\ballFields\s*\(", code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.WARNING,
                rule_id="STYLE-010",
                message="操作插件里除非字段很多，否则不要直接使用 allFields()",
                fix_hint="按实际业务显式准备字段，优先 e.getFieldKeys().add(...) 或 entryFields(...)",
                source_line=line.strip(),
            ))

        if SQL_DIALECT_PATTERN.search(line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="STYLE-012",
                message="检测到可能的数据库方言 SQL 关键字，跨库兼容性差",
                fix_hint="改为 KSQL 或平台查询接口，避免 limit/rownum/nvl/isnull/top 等方言写法",
                source_line=line.strip(),
            ))

        issues.extend(check_contracts(filepath, lineno, line, raw_code_line))

        if "ResManager.loadKDString" not in line and "String.format" not in line and CHINESE_CONCAT_PATTERN.search(line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.INFO,
                rule_id="STYLE-013",
                message="中文提示语存在拼接，后续多语言翻译时语序容易失真",
                fix_hint="使用完整句模板 + String.format(ResManager.loadKDString(...), ...)",
                source_line=line.strip(),
            ))

        if loop_line and LOOP_UPDATE_VIEW_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="STYLE-014",
                message="禁止在循环中调用 updateView()，界面刷新成本高",
                fix_hint="循环结束后统一执行局部刷新",
                source_line=line.strip(),
            ))

        if loop_line and LOOP_REDIS_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="STYLE-016",
                message="禁止在循环中频繁访问 Redis，容易造成缓存压力",
                fix_hint="减少访问次数，优先批量读取或增加本地缓存",
                source_line=line.strip(),
            ))

        if loop_line and LOOP_ORM_CREATE_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="STYLE-022",
                message="禁止在循环中频繁调用 ORM.create()，容易造成性能问题",
                fix_hint="先批量组织数据，按批次处理",
                source_line=line.strip(),
            ))

        if loop_line and LOOP_DISPATCH_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="STYLE-023",
                message="禁止在循环中调用 DispatchServiceHelper.invoke*()，远程调用放进循环容易放大时延和失败面",
                fix_hint="合并调用、批量调用或先聚合参数",
                source_line=line.strip(),
            ))

        query_update_hit = False
        query_update_var = ""
        if SAVE_SERVICE_PATTERN.search(code_line):
            for var_name in list(query_result_vars) + list(query_result_entity_vars) + list(active_query_loop_vars) + list(single_line_query_loop_vars):
                if re.search(rf"\b{re.escape(var_name)}\b", code_line):
                    query_update_hit = True
                    query_update_var = var_name
                    break

        if not query_update_hit:
            for var_name in list(query_result_entity_vars) + list(active_query_loop_vars) + list(single_line_query_loop_vars):
                if re.search(rf"\b{re.escape(var_name)}\s*\.\s*set\s*\(", code_line):
                    query_update_hit = True
                    query_update_var = var_name
                    break

        if not query_update_hit:
            for var_name in query_result_vars:
                if re.search(rf"\b{re.escape(var_name)}\s*\.\s*get\s*\([^)]*\)\s*\.\s*set\s*\(", code_line):
                    query_update_hit = True
                    query_update_var = var_name
                    break

        if query_update_hit:
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.WARNING,
                rule_id="STYLE-017",
                message="QueryServiceHelper.query(...) 返回的是扁平查询结果，不应直接当成可更新实体使用",
                fix_hint="先看 skills/ok-cosmic/assets/snippets/query/BatchQuerySample.java 的“query -> id -> load -> update”桥接样例，先查 id，再 load 实体包后更新保存",
                source_line=line.strip(),
            ))

        brace_depth += code_line.count("{") - code_line.count("}")

    return issues
