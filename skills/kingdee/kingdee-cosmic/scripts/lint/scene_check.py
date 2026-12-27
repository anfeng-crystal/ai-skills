# -*- coding: utf-8 -*-
"""场景错配检查 (SCENE-*) — 来源: anti-patterns.md 场景错配表"""

import re
from typing import List, Optional, Set, Tuple

from .base import (
    LintIssue,
    Severity,
    analyze_java_context,
    analyze_plugin_context,
    classify_lines,
    code_for_structure,
    detect_listener_interfaces,
    detect_plugin_type,
    parse_java,
)


INITIALIZE_UI_PATTERN = re.compile(
    r"getView\s*\(\)\s*\.\s*"
    r"(setEnable|setVisible|updateView|show\w+|setFocus|setMustInput|setCaption)\s*\("
)
INITIALIZE_LISTENER_PATTERN = re.compile(r"add\w*Listener[s]?\s*\(")
BIND_MUTATION_PATTERN = re.compile(
    r"(?:(?:getModel\s*\(\)|\bmodel)\s*\.\s*"
    r"(setValue|deleteEntryRow|createNewEntryRow|insertEntryRow|batchCreateNewEntryRow|setDataEntity)\s*\()"
    r"|(?:\.\s*setValueFast\s*\()"
)
META_TABLE_PATTERN = re.compile(r"\bt_meta_[A-Za-z0-9_]+\b", re.IGNORECASE)
ENTITY_METADATA_CREATE_PATTERN = re.compile(
    r"EntityMetadataCache\s*\.\s*getDataEntityType\s*\([^)]*\)\s*\.\s*createInstance\s*\("
)
# SCENE-012: propertyChanged 中无条件 setValue 检测
_PC_SETVALUE_PATTERN = re.compile(
    r"(?:getModel\s*\(\)\s*\.\s*setValue|model\s*\.\s*setValue|\.\s*setValueFast)\s*\("
)
_PC_GUARD_PATTERN = re.compile(r"getProperty\s*\(\s*\)|getChangeSet\s*\(\s*\)")


def _query_matches(lang, query_source: str, root_node):
    """执行 tree-sitter 查询，兼容 0.26 QueryCursor 与旧 Query.matches。"""
    import tree_sitter

    query = tree_sitter.Query(lang, query_source)
    cursor_type = getattr(tree_sitter, "QueryCursor", None)
    if cursor_type is not None:
        try:
            cursor = cursor_type(query)
        except TypeError:
            # 兼容少数将 Query 传给 matches() 的过渡版绑定。
            cursor = cursor_type()
            return cursor.matches(query, root_node)
        return cursor.matches(root_node)

    legacy_matches = getattr(query, "matches", None)
    if legacy_matches is None:
        raise RuntimeError("当前 tree-sitter 版本不支持查询 matches")
    return legacy_matches(root_node)


def _capture_map(match) -> dict:
    """归一化 Query/QueryCursor.matches() 的捕获映射。"""
    if isinstance(match, dict):
        return match
    if isinstance(match, tuple) and len(match) > 1 and isinstance(match[1], dict):
        return match[1]
    return {}


def _first_capture(captures: dict, name: str):
    """取得命名捕获的首个节点，兼容单节点与节点列表。"""
    nodes = captures.get(name)
    if isinstance(nodes, (list, tuple)):
        return nodes[0] if nodes else None
    return nodes


def _review_transaction_boundaries(filepath, tree, lang, issues):
    """只定位实际操作插件中的宿主调用，不推断锁是否必要或权限是否正确。"""
    imports = {re.sub(rb"\s+", b"", child.text) for child in tree.root_node.named_children
               if child.type == "import_declaration"}
    sdk_lock = bool(imports & {b"importkd.bos.dlock.DLock;", b"importkd.bos.dlock.*;"})
    query = '(method_declaration name: (identifier) @name body: (block) @body) @method'
    for match in _query_matches(lang, query, tree.root_node):
        captures = _capture_map(match)
        method = _first_capture(captures, "method")
        event = _first_capture(captures, "name").text
        if event not in {b"beginOperationTransaction", b"endOperationTransaction",
                         b"rollbackOperation", b"afterExecuteOperationTransaction"}:
            continue
        if not _is_inherited_plugin_method(method):
            continue
        pending = [_first_capture(captures, "body")]
        while pending:
            node = pending.pop()
            if node.type in {"class_body", "class_declaration", "lambda_expression"}:
                continue
            pending.extend(reversed(node.named_children))
            if node.type == "method_invocation":
                name = node.child_by_field_name("name")
                if not name or name.text != b"getOperationContext":
                    continue
                parent = node.parent
                while parent and parent.type == "parenthesized_expression":
                    node, parent = parent, parent.parent
                if parent and parent.type in {"method_invocation", "field_access"} and parent.child_by_field_name("object") == node:
                    issues.append(LintIssue(filepath, name.start_point[0] + 1, Severity.WARNING, "SCENE-017",
                                            "事务回调直接解引用操作上下文",
                                            "核对该时点能否取得上下文，覆盖空值与按主键、直接传包两种操作入口。"))
            if event == b"beginOperationTransaction" and node.type == "local_variable_declaration":
                declared = node.child_by_field_name("type")
                if not declared or not (declared.text == b"kd.bos.dlock.DLock" or
                                         (sdk_lock and declared.text == b"DLock")):
                    continue
                if any(part.type == "variable_declarator" and part.child_by_field_name("value") is not None
                       and part.child_by_field_name("value").type == "method_invocation"
                       for part in node.named_children):
                    issues.append(LintIssue(filepath, node.start_point[0] + 1, Severity.INFO, "SCENE-018",
                                            "核对本次操作取得的分布式锁",
                                            "分开核对引用保护与记账。查动作、冲突键、部分取锁失败和事务完成后的释放证据。"))


def _review_native_calls(filepath, tree, lang, issues):
    """定位需对照实际配置的调用，避免推定权限和业务错误。"""
    registered = set()
    query = "(method_invocation name: (identifier) @name arguments: (argument_list) @args) @call"
    for match in _query_matches(lang, query, tree.root_node):
        captures = _capture_map(match)
        call = _first_capture(captures, "call")
        name = _first_capture(captures, "name").text.decode()
        args = _first_capture(captures, "args").named_children
        if name.startswith("add") and name.endswith("Listener") and any(a.type == "this" for a in args):
            registered.add(name[3:])
        if name not in {"checkPermission", "setEnable", "setValue", "setMustInput", "addCustomQFilter"}:
            continue
        owner = call.parent
        while owner and owner.type not in {"method_declaration", "lambda_expression", "class_body"}:
            owner = owner.parent
        event = owner.child_by_field_name("name") if owner else None
        method = event.text.decode() if event else ""
        receiver = call.child_by_field_name("object")
        if (name == "checkPermission" and receiver and receiver.text.split(b".")[-1] == b"PermissionServiceHelper"
                and len([a for a in args if not a.type.endswith("comment")]) == 4):
            rule, hint = "SCENE-013", "核对目标 SDK 四参重载是否忽略隔离维度，按动作另核组织和记录范围。"
        elif method == "afterCreateNewData" and name == "setValue":
            rule, hint = "SCENE-014", "对照字段默认值与复制规则，保留有依据的补值，避免覆盖平台已给值。"
        elif method in {"beforeBindData", "afterBindData"} and name in {"setEnable", "setMustInput"}:
            rule, hint = "SCENE-015", "对照字段属性、状态和界面规则，检查重开及切换状态。"
        elif method == "beforeF7Select" and name == "addCustomQFilter":
            rule, hint = "SCENE-016", "先核引用实体、原生 F7 和组织条件，仅补缺口，保存时复核已选引用。"
        else:
            continue
        issues.append(LintIssue(filepath, call.start_point[0] + 1, Severity.INFO,
                                rule, f"复核 {name} 的适用范围", hint))
    return registered


def check(filepath: str, lines: List[str]) -> List[LintIssue]:
    """执行场景错配检查，返回问题列表。"""
    issues: List[LintIssue] = []
    listeners = detect_listener_interfaces(lines)
    tree, lang = parse_java(lines)
    method_context, _ = analyze_java_context(lines, tree=tree)
    plugin_context = analyze_plugin_context(lines)
    skip_lines = classify_lines(lines)

    # 有状态上下文
    _model_alias_vars: Set[str] = set()  # 追踪操作插件中 getModel() 赋值的变量名
    current_method: Optional[str] = None

    # ── 逐行检查 ──
    for i, line in enumerate(lines):
        lineno = i + 1
        code_line = code_for_structure(line)
        method_name = (method_context[i] or "").lower()
        is_op_line = plugin_context[i] == "op"

        if method_context[i] != current_method:
            _model_alias_vars.clear()
            current_method = method_context[i]

        # SCENE-001: 操作插件不应调 getView()
        if is_op_line and not skip_lines[i]:
            if re.search(r"this\s*\.\s*getView\s*\(\s*\)", code_line) or re.search(r"getView\(\)", code_line):
                if not re.search(r"(log\.|getContextSample\s*\()", code_line):
                    issues.append(LintIssue(
                        file=filepath, line=lineno,
                        severity=Severity.ERROR,
                        rule_id="SCENE-001",
                        message="操作插件中调用 getView()：操作插件无 UI 上下文",
                        fix_hint="使用 log 记录日志或 OpUtils.addErrorMessage() 报告错误",
                        source_line=line.strip(),
                    ))

        # SCENE-002: 操作插件不应通过 model 操作
        if is_op_line and not skip_lines[i]:
            if re.search(r"this\s*\.\s*getModel\s*\(\s*\)\s*\.\s*setValue", code_line):
                issues.append(LintIssue(
                    file=filepath, line=lineno,
                    severity=Severity.ERROR,
                    rule_id="SCENE-002",
                    message="操作插件中调用 getModel().setValue()：操作插件不通过 model 操作",
                    fix_hint="直接操作 DynamicObject 数据包: dataEntity.set(\"field\", value)",
                    source_line=line.strip(),
                ))
            else:
                # 追踪 model 别名: Type varName = this.getModel() 或 getModel()
                _model_assign = re.search(
                    r'\b(\w+)\s*=\s*(?:this\s*\.\s*)?getModel\s*\(\s*\)', code_line
                )
                if _model_assign:
                    _model_alias_vars.add(_model_assign.group(1))
                # 检测 model 别名调用 setValue
                for _mvar in _model_alias_vars:
                    if re.search(rf'\b{re.escape(_mvar)}\s*\.\s*setValue\s*\(', code_line):
                        issues.append(LintIssue(
                            file=filepath, line=lineno,
                            severity=Severity.ERROR,
                            rule_id="SCENE-002",
                            message=f"操作插件中通过 model 变量 '{_mvar}' 调用 setValue()：操作插件不通过 model 操作",
                            fix_hint="直接操作 DynamicObject 数据包: dataEntity.set(\"field\", value)",
                            source_line=line.strip(),
                        ))
                        break

        # SCENE-003: registerListener 中读数据
        if method_name == "registerlistener" and re.search(r"(getModel|getValue)\s*\(", code_line) and not skip_lines[i]:
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.WARNING,
                rule_id="SCENE-003",
                message="在 registerListener 中调用 getValue()：此时数据尚未绑定",
                fix_hint="推迟到 afterBindData() 中处理",
                source_line=line.strip(),
            ))

        # SCENE-006: initialize 中注册监听
        if method_name == "initialize" and INITIALIZE_LISTENER_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="SCENE-006",
                message="禁止在 initialize() 中注册监听事件",
                fix_hint="将 addXxxListener(...) 挪到 registerListener() 中",
                source_line=line.strip(),
            ))

        # SCENE-007: initialize 中做 UI 状态逻辑
        if method_name == "initialize" and INITIALIZE_UI_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="SCENE-007",
                message="禁止在 initialize() 中处理 UI 状态或弹窗逻辑",
                fix_hint="将界面控制逻辑挪到 afterBindData() 或正确的 UI 事件中",
                source_line=line.strip(),
            ))

        # SCENE-008: before/afterBindData 中修改数据对象
        if method_name in {"beforebinddata", "afterbinddata"} and BIND_MUTATION_PATTERN.search(code_line):
            before_bind = method_name == "beforebinddata"
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.WARNING if before_bind else Severity.ERROR,
                rule_id="SCENE-008",
                message=(
                    "beforeBindData() 中存在数据变更：修改字段值会置数据修改标志，退出可能提示未保存"
                    if before_bind else "不要在 afterBindData() 中修改字段值或数据对象"
                ),
                fix_hint=(
                    "按目的核对事件：字段默认值和原生计算不足时再用 afterCreateNewData，交互联动放 propertyChanged；beforeBindData 用于参与绑定的视图属性，其他数据变更需核对目标接口与修改标志影响"
                    if before_bind else
                    "afterBindData 用于根据已有字段值设置可见、可用等界面状态；数据变更按目的放 afterCreateNewData、propertyChanged 或正确的业务事件"
                ),
                source_line=line.strip(),
            ))

        # SCENE-009: 直接访问平台元数据表
        if META_TABLE_PATTERN.search(code_line) and not skip_lines[i]:
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="SCENE-009",
                message="业务代码禁止直接访问平台元数据表 t_meta_xxx",
                fix_hint="使用元数据脚本或平台 API 获取字段/实体信息，不要直接查 t_meta_xxx",
                source_line=line.strip(),
            ))

        # SCENE-010: 用其他实体 createInstance() 构造引用对象
        if ENTITY_METADATA_CREATE_PATTERN.search(code_line):
            issues.append(LintIssue(
                file=filepath, line=lineno,
                severity=Severity.ERROR,
                rule_id="SCENE-010",
                message="直接用 EntityMetadataCache.getDataEntityType(...).createInstance() 构造对象，容易出现引用类型不一致",
                fix_hint="优先通过当前实体属性复杂类型或当前实体元数据 createInstance()",
                source_line=line.strip(),
            ))

    # ── 方法级检查: propertyChanged 无条件 setValue ──
    _check_unguarded_setvalue_in_property_changed(filepath, lines, method_context, skip_lines, issues)

    # ── 文件级检查: Listener 注册 ──
    registered = _review_native_calls(filepath, tree, lang, issues)
    _review_transaction_boundaries(filepath, tree, lang, issues)
    if listeners:
        has_register = any(
            re.search(r"void\s+registerListener\s*\(", l) for l in lines
        )
        if not has_register:
            # 共享监听器可由表单生命周期调用其注册方法。仍需核对调用链。
            delegated = all(item.split(".")[-1] in registered for item in listeners)
            issues.append(LintIssue(
                file=filepath, line=1,
                severity=Severity.INFO if delegated else Severity.WARNING,
                rule_id="SCENE-004",
                message="监听器已有注册调用，需核对宿主调用链" if delegated else
                        f"实现了 Listener 接口 ({', '.join(listeners)}) 但未找到 registerListener 方法",
                fix_hint="核对宿主 registerListener 是否调用注册方法，避免重复注册" if delegated else
                         "核对宿主 registerListener() 中的对应监听注册",
            ))
        else:
            # SCENE-005: 有 registerListener 但没有 addXxxListener 调用
            # 使用 AST 树精确定位 registerListener 方法体
            has_add_listener = False
            try:
                query_source = (
                    "(method_declaration name: (identifier) @name "
                    "body: (block) @body)"
                )
                for match in _query_matches(lang, query_source, tree.root_node):
                    captures = _capture_map(match)
                    name_node = _first_capture(captures, "name")
                    body_node = _first_capture(captures, "body")
                    if name_node is None or body_node is None:
                        continue
                    if name_node.text.decode("utf-8") == "registerListener":
                        raw_body_text = body_node.text.decode("utf-8")
                        clean_body_lines = [
                            code_for_structure(body_line)
                            for body_line in raw_body_text.splitlines()
                        ]
                        body_text = "\n".join(clean_body_lines)
                        if re.search(r"add\w*Listener[s]?\s*\(", body_text):
                            has_add_listener = True
            except Exception:
                # 降级：如果 AST 失败，假设通过避免误报
                has_add_listener = True

            if not has_add_listener:
                issues.append(LintIssue(
                    file=filepath, line=1,
                    severity=Severity.WARNING,
                    rule_id="SCENE-005",
                    message=f"实现了 Listener 接口 ({', '.join(listeners)}) 但 registerListener 中未调用 addXxxListener()",
                    fix_hint="在 registerListener() 中调用对应的 addXxxListener(this) 注册",
                ))

    # ── 文件级检查: 继承型插件 @Override 不调 super ──
    is_op, is_ui, is_other = detect_plugin_type(lines)
    is_inheritable = is_op or is_ui or is_other
    if is_inheritable:
        _check_missing_super(filepath, lines, issues, tree=tree, lang=lang)

    return issues


def _check_unguarded_setvalue_in_property_changed(
    filepath: str, lines: List[str],
    method_context: List, skip_lines: List[bool], issues: List[LintIssue],
):
    """SCENE-012: propertyChanged 中调用 setValue 但未判断 getProperty() 或 getChangeSet()，死循环风险。"""
    # 收集 propertyChanged 方法体的行范围
    ranges: List[Tuple[int, int]] = []
    start: int = -1
    for i, mc in enumerate(method_context):
        if mc and mc.lower() == "propertychanged":
            if start < 0:
                start = i
        else:
            if start >= 0:
                ranges.append((start, i))
                start = -1
    if start >= 0:
        ranges.append((start, len(lines)))

    for s, e in ranges:
        has_set_value = False
        has_guard = False
        first_sv_line: int = -1
        for i in range(s, e):
            if skip_lines[i]:
                continue
            code = code_for_structure(lines[i])
            if _PC_SETVALUE_PATTERN.search(code):
                if not has_set_value:
                    first_sv_line = i
                has_set_value = True
            if _PC_GUARD_PATTERN.search(code):
                has_guard = True
        if has_set_value and not has_guard:
            issues.append(LintIssue(
                file=filepath, line=first_sv_line + 1,
                severity=Severity.ERROR,
                rule_id="SCENE-012",
                message="propertyChanged 中调用 setValue 但未判断 e.getProperty().getName()，可能导致死循环（栈溢出）",
                fix_hint="先用 e.getProperty().getName().equals(\"目标字段\") 守卫，赋值前比对新旧值避免无限递归",
                source_line=lines[first_sv_line].strip(),
            ))


# 继承型插件生命周期候选（是否必须调用及其位置须核父实现，全小写）
_LIFECYCLE_METHODS = {
    "initialize", "registerlistener", "preopenform",
    "createnewdata", "aftercreatenewdata", "loaddata", "afterloaddata",
    "beforebinddata", "afterbinddata", "aftercopydata",
    "propertychanged", "beforedooperation", "afterdooperation",
    "beforeitemclick", "itemclick", "beforeclick", "click",
    "beforef7select", "confirmcallback", "closedcallback",
    "clientcallback", "beforeclosed", "customevent",
    "afteraddrow", "afterdeleterow", "afterdeleteentry", "destory",
    "onpreparepropertys", "onaddvalidators",
    "beforeexecuteoperationtransaction", "beginoperationtransaction",
    "endoperationtransaction", "afterexecuteoperationtransaction",
    "onreturnoperation",
    "setfilter", "beforedoselectrow",
}

def _is_inherited_plugin_method(method_node) -> bool:
    """只认方法所属类的显式插件父类，不把外层/implements 上下文套进来。"""
    body = method_node.parent
    owner = body.parent if body is not None and body.type == "class_body" else None
    if owner is None or owner.type != "class_declaration":
        return False
    superclass = owner.child_by_field_name("superclass")
    return superclass is not None and any(detect_plugin_type([
        superclass.text.decode("utf-8")
    ]))


def _has_same_scope_super_call(body_node, method_name: str) -> bool:
    """检测当前执行作用域内的调用；不证明分支覆盖、参数或调用顺序。"""
    separate_scopes = {
        "class_body", "class_declaration", "interface_declaration",
        "enum_declaration", "record_declaration", "annotation_type_declaration",
        "lambda_expression",
    }
    pending = [body_node]
    while pending:
        node = pending.pop()
        if node.type in separate_scopes:
            continue
        if node.type == "method_invocation":
            receiver = node.child_by_field_name("object")
            name = node.child_by_field_name("name")
            if (receiver is not None and receiver.type == "super"
                    and name is not None and name.text.decode("utf-8") == method_name):
                return True
        pending.extend(node.named_children)
    return False


def _check_missing_super(filepath: str, lines: List[str],
                         issues: List[LintIssue],
                         tree=None, lang=None):
    """提示核对缺少同作用域 super 调用的继承型生命周期方法。"""
    try:
        if tree is None or lang is None:
            tree, lang = parse_java(lines)

        query_source = """
            (method_declaration
                name: (identifier) @name
                body: (block) @body
            ) @method
        """

        for match in _query_matches(lang, query_source, tree.root_node):
            captures = _capture_map(match)
            method_node = _first_capture(captures, "method")
            if method_node is None:
                continue

            # Check @Override
            is_override = False
            for child in method_node.children:
                if child.type == "modifiers":
                    for mod in child.children:
                        if mod.type == "marker_annotation" and "Override" in mod.text.decode('utf-8'):
                            is_override = True

            if not is_override:
                continue


            # Get Method Name
            name_node = _first_capture(captures, "name")
            if name_node is None:
                continue
            method_name = name_node.text.decode('utf-8')

            if method_name.lower() not in _LIFECYCLE_METHODS:
                continue

            # Use the AST owner, not the surrounding line's plugin context.
            method_line = name_node.start_point[0]
            if not _is_inherited_plugin_method(method_node):
                continue

            # Check if super.methodName() exists in the body
            body_node = _first_capture(captures, "body")
            if body_node is None:
                continue
            if not _has_same_scope_super_call(body_node, method_name):
                issues.append(LintIssue(
                    file=filepath, line=method_line + 1,
                    severity=Severity.WARNING,
                    rule_id="SCENE-011",
                    message=f"继承型插件 @Override {method_name}() 未发现当前方法作用域中的 super.{method_name}() 调用，需核对父实现",
                    fix_hint=f"核对实际父实现及生命周期合同；有必要逻辑时按规定位置调用 super.{method_name}(...)，已确认空实现可有意省略；接口型插件无需补类 super 调用",
                    source_line=method_name,
                ))
    except Exception:
        # 降级：如果 AST 失败，不做检查，避免由于解析失败导致的误报
        pass
