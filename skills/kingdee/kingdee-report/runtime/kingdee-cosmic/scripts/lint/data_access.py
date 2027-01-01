"""Source-level checks shared by Java and server-side KingScript."""

import re

from .base import LintIssue, Severity


READS = {
    "WorkflowServiceHelper": {"inProcess", "getProcessInstancePropertiesByBusinesskey",
                              "getBizProcessStatus"},
    "QueryServiceHelper": {"query", "queryOne", "queryDataSet", "exists", "exist",
                           "queryByDate", "queryPrimaryKeys", "getAllBillNo",
                           "queryWithPermAndBdCtrl", "queryCountWithPermAndBdCtrl"},
    "BusinessDataServiceHelper": {"load", "loadSingle", "loadFromCache", "loadSingleFromCache",
                                  "loadHead", "loadWithPermission", "loadRefence"},
    "QueryUtils": {"queryDataSet", "querySingle", "querySingleByPk", "queryPkByNumber",
                   "queryAsSet", "queryAsMap", "queryAsList"},
    "ORM": {"query", "queryOne", "queryDataSet", "exists", "load"},
}
WRITES = {
    "SaveServiceHelper": {"save", "update", "saveOperate"},
    "OperationServiceHelper": {"executeOperate"},
    "BusinessDataServiceHelper": {"save", "delete"},
    "DeleteServiceHelper": {"delete"},
    "ORM": {"save", "update"},
}
DB_METHODS = {"execute", "executeBatch", "update", "query", "queryDataSet", "queryPeekingDataSet"}
CALL_TYPES = {"method_invocation", "call_expression"}
FUNCTION_TYPES = {"method_declaration", "constructor_declaration", "method_definition",
                  "function_declaration", "function_expression", "arrow_function", "lambda_expression"}
ITERATORS = {"forEach", "forEachRemaining", "forEachOrdered", "map", "flatMap",
             "peek", "filter", "reduce", "some", "every"}
LOOPS = {"for_statement", "enhanced_for_statement", "for_in_statement", "while_statement", "do_statement"}
PLATFORM = set(READS) | set(WRITES) | {"DB", "DBRoute", "QFilter"}


def text(node):
    return node.text.decode("utf-8") if node is not None else ""


def walk(node):
    yield node
    for child in node.named_children:
        yield from walk(child)


def call_parts(node):
    """Return receiver, method name and arguments without counting strings or comments as calls."""
    if node.type == "method_invocation":
        obj, name = node.child_by_field_name("object"), node.child_by_field_name("name")
    else:
        func = node.child_by_field_name("function")
        if func is None:
            return "", "", []
        obj = func.child_by_field_name("object")
        name = func.child_by_field_name("property") if obj else func
    args = node.child_by_field_name("arguments")
    return text(obj), text(name), [n for n in args.named_children if "comment" not in n.type] if args else []


def imports(root):
    names, statics = {}, {}
    for decl in root.named_children:
        if decl.type == "import_declaration":
            value = re.sub(r"\s+", "", text(decl).removeprefix("import").strip().rstrip(";"))
            if value.startswith("statickd.bos."):
                owner, method = value.removeprefix("static").rsplit(".", 1)
                if method == "*" and owner == "kd.bos.db.DB":
                    statics.update(dict.fromkeys(DB_METHODS, "DB"))
                elif owner.rsplit(".", 1)[-1] in PLATFORM:
                    statics[method] = owner.rsplit(".", 1)[-1]
            elif not value.endswith(".*"):
                short = value.rsplit(".", 1)[-1]
                names[short] = short if value.startswith(("kd.bos.", "kd.cd.")) else ""
        elif decl.type == "import_statement":
            platform = text(decl.child_by_field_name("source")).strip("'\"").startswith("@cosmic/")
            for item in walk(decl):
                if item.type == "import_specifier":
                    name = text(item.child_by_field_name("name"))
                    alias = text(item.child_by_field_name("alias")) or name
                    names[alias] = name if platform else ""
                elif item.type == "namespace_import":
                    names[text(item.named_children[-1])] = "@cosmic" if platform else ""
        elif decl.type in {"class_declaration", "interface_declaration"}:
            names[text(decl.child_by_field_name("name"))] = ""
    return names, statics


def optional_callback(call):
    """A Java Optional chain visits at most one item. A subsequent stream is a new receiver."""
    while call is not None and call.type == "method_invocation":
        receiver, method, _ = call_parts(call)
        if method not in {"map", "flatMap", "filter", "or"}:
            return receiver in {"Optional", "java.util.Optional"} and method in {"of", "ofNullable", "empty"}
        call = call.child_by_field_name("object")
    return False


def loop_context(node):
    child, parent = node, node.parent
    while parent is not None:
        if parent.type in LOOPS:
            once = [parent.child_by_field_name(k) for k in ("init", "initializer", "value", "right")]
            if child not in once:
                yield parent
        elif parent.type in FUNCTION_TYPES:
            if parent.type not in {"lambda_expression", "arrow_function", "function_expression"}:
                break
            args = parent.parent
            call = args.parent if args and args.type in {"arguments", "argument_list"} else None
            if (call and call.type in CALL_TYPES and call_parts(call)[1] in ITERATORS
                    and not optional_callback(call)):
                yield parent
        child, parent = parent, parent.parent


def bound_batch(loop, args, declarations):
    """Check whether this call actually consumes the chunk produced by this loop."""
    if loop.type in {"enhanced_for_statement", "for_in_statement"}:
        item = text(loop.child_by_field_name("name") or loop.child_by_field_name("left"))
        source = text(loop.child_by_field_name("value") or loop.child_by_field_name("right"))
        item_type = text(loop.child_by_field_name("type"))
        collection = re.search(r"(?:List|Collection|Set)\s*<|\[\]", item_type)
        partitioned = re.search(r"\b(?:partition|chunk|chunked)\s*\(", source)
        if not (collection or partitioned) or not item:
            return False
        def is_chunk(expr):
            return expr.type == "identifier" and text(expr) == item
    elif loop.type == "for_statement":
        update = text(loop.child_by_field_name("update") or loop.child_by_field_name("increment"))
        step = re.fullmatch(r"\s*(\w+)\s*\+=\s*(\w+)\s*", update)
        if not step or step[2] in {"0", "1"}:
            return False
        def is_chunk(expr):
            if expr.type not in CALL_TYPES:
                return False
            _, method, bounds = call_parts(expr)
            if method not in {"subList", "slice", "copyOfRange"} or len(bounds) < 2 or text(bounds[-2]) != step[1]:
                return False
            end = resolve(bounds[-1], declarations)
            options = (call_parts(end)[2] if end.type in CALL_TYPES and call_parts(end)[1] == "min"
                       else [end])
            return any(re.sub(r"\s+", "", text(arg)) in {f"{step[1]}+{step[2]}", f"{step[2]}+{step[1]}"} for arg in options)
    else:
        return False

    def consumes(expr, seen):
        if is_chunk(expr):
            return True
        if expr.type == "identifier":
            name = text(expr)
            binding = declarations.get(name)
            if name not in seen and binding is not None and loop.start_byte < binding.start_byte < expr.start_byte:
                return consumes(binding, seen | {name})
        if expr.type in CALL_TYPES and call_parts(expr)[1] in {"get", "at", "getFirst", "getLast"}:
            return False
        if expr.type in {"subscript_expression", "array_access"}:
            return False
        return any(consumes(n, seen) for n in expr.named_children)

    return any(consumes(arg, set()) for arg in args)


def accumulates_filter(node, receiver, args, declarations):
    """A loop can slice its inputs yet build one predicate for all chunks."""
    assignment = node.parent
    if (node.type != "method_invocation" or assignment.type != "assignment_expression"
            or text(assignment.child_by_field_name("left")) != receiver):
        return False
    loop = next(loop_context(node), None)
    if loop is None or not bound_batch(loop, args, declarations):
        return False
    # Only warn about a QFilter that survives this iteration. A filter created
    # inside the loop may legitimately combine several conditions for one call.
    scope = loop.parent
    while scope is not None and scope.type not in FUNCTION_TYPES:
        if scope.type == "block":
            for decl in scope.named_children:
                if decl.start_byte >= loop.start_byte:
                    break
                if decl.type == "local_variable_declaration" and any(
                        var.type == "variable_declarator" and text(var.child_by_field_name("name")) == receiver
                        for var in decl.named_children):
                    return text(decl.child_by_field_name("type")).split(".")[-1] == "QFilter"
        scope = scope.parent
    return False


def qualified_owner(receiver, method, names, statics):
    receiver = re.sub(r"\s+", "", receiver)
    if not receiver:
        return statics.get(method, "")
    if receiver in {"ORM.create()", "kd.bos.orm.ORM.create()"}:
        return "ORM"
    parts = receiver.split(".")
    if len(parts) > 1:
        if receiver.startswith(("kd.bos.", "kd.cd.")) or names.get(parts[0]) == "@cosmic":
            return parts[-1]
        return ""
    return names.get(receiver, receiver)


def resolve(node, declarations):
    seen = set()
    while node is not None and node.type == "identifier" and text(node) not in seen:
        name = text(node)
        value = declarations.get(name)
        if value is None or value.start_byte >= node.start_byte:
            break
        seen.add(name)
        node = value
    return node


def positive_limit(limit, loop):
    if limit.isdigit():
        return int(limit) > 0
    if not re.fullmatch(r"\w+", limit):
        return False
    # A guard may precede a try block enclosing the loop. Ignore guards in sibling branches.
    scope = loop.parent
    while scope and scope.type not in FUNCTION_TYPES:
        for stmt in scope.named_children:
            if stmt.start_byte >= loop.start_byte:
                break
            if stmt.type != "if_statement" or stmt.end_byte > loop.start_byte:
                continue
            predicate = text(stmt.child_by_field_name("condition"))
            if re.sub(r"\s+", "", predicate) != f"({limit}<=0)":
                continue
            branch = stmt.child_by_field_name("consequence")
            if branch.type == "return_statement" or (branch.type == "block" and
                    any(s.type == "return_statement" for s in branch.named_children)):
                return True
        scope = scope.parent
    return False


def keyset_page(node, loop, method, args, declarations):
    """Require this query's own ascending id filter, bounded page and cursor advance."""
    if (node.type != "method_invocation" or method not in {"query", "queryPrimaryKeys"}
            or loop.type not in {"while_statement", "do_statement", "for_statement"}
            or node.parent.type != "variable_declarator" or len(args) < 4
            or not re.fullmatch(r'"id\s+asc"', text(args[-2]), re.I)
            or not positive_limit(text(resolve(args[-1], declarations)), loop)):
        return False

    filters = resolve(args[-3], declarations)
    if filters.type == "method_invocation" and call_parts(filters)[1] == "toArray":
        filters = resolve(filters.child_by_field_name("object"), declarations)
    if filters is None or filters.start_byte <= loop.start_byte:
        return False
    cursors = set()
    for predicate in walk(filters):
        if predicate.type == "object_creation_expression":
            if text(predicate.child_by_field_name("type")) != "QFilter":
                continue
        elif predicate.type != "method_invocation" or call_parts(predicate)[1] != "and":
            continue
        match = re.fullmatch(r'\(\s*"id"\s*,\s*QCP\s*\.\s*large_than\s*,\s*(\w+)\s*\)',
                             text(predicate.child_by_field_name("arguments")))
        if match:
            cursors.add(match[1])
    if not cursors:
        return False

    page = text(node.parent.child_by_field_name("name"))
    last = f'{page}.get({page}.size()-1)'
    if method == "query":
        last += '.getLong("id")'
    return any(n.type == "assignment_expression" and n.start_byte > node.end_byte
               and text(n.child_by_field_name("left")) in cursors
               and text(n.child_by_field_name("operator")) == "="
               and re.sub(r"\s+", "", text(n.child_by_field_name("right"))) == last
               for statement in loop.child_by_field_name("body").named_children
               if statement.type == "expression_statement" for n in statement.named_children)


def fixed_sql_fragment(node, declarations, seen=frozenset()):
    """Literals, fixed alternatives and counts of '?' cannot introduce unbound data."""
    node = resolve(node, declarations)
    if node is None or node.id in seen:
        return False
    seen = seen | {node.id}
    if node.type in {"string_literal", "string"}:
        return True
    if node.type == "ternary_expression":
        return all(fixed_sql_fragment(node.child_by_field_name(key), declarations, seen)
                   for key in ("consequence", "alternative"))
    if node.type == "binary_expression" and text(node.child_by_field_name("operator")) == "+":
        return all(fixed_sql_fragment(node.child_by_field_name(key), declarations, seen)
                   for key in ("left", "right"))
    if node.type == "method_invocation":
        obj, method, args = call_parts(node)
        if obj == "String" and method == "join" and len(args) == 2 and text(args[0]) == '","':
            if args[1].type == "method_invocation":
                obj, method, copies = call_parts(args[1])
                return (obj in {"Collections", "java.util.Collections"} and method == "nCopies"
                        and len(copies) == 2 and text(copies[1]) == '"?"')
    return False


def physical_filter(expr, declarations):
    """Inspect only the filter expression, never its bound values or quoted data."""
    pending, fragments, expanded = [expr], [], set()
    while pending:
        node = resolve(pending.pop(), declarations)
        if node.type in {"string", "string_literal", "template_string"}:
            fragments.append(text(node)[1:-1])
        elif (node.type == "binary_expression" and text(node.child_by_field_name("operator")) == "+"
              and node.id not in expanded):
            expanded.add(node.id)
            pending.extend((node.child_by_field_name("right"), node.child_by_field_name("left")))
        elif node.type == "parenthesized_expression":
            pending.append(next(n for n in node.named_children if "comment" not in n.type))
        else:
            fragments.append("\0")  # Do not join known words across an unknown expression.
    clause = re.sub(r"'(?:''|[^'])*'|/\*.*?\*/|--[^\n]*", " ", "".join(fragments), flags=re.S)
    return bool(re.search(r"\b(?:from|join)\s+(?:\w+\.)?tk?_\w+", clause, re.I))


def is_unbounded_projection(owner, method, args, declarations):
    if owner not in {"QueryServiceHelper", "BusinessDataServiceHelper", "ORM"}:
        return False
    if method not in {"query", "queryDataSet", "load"}:
        return False
    # Five-argument query has two signatures. A literal "*" in slot 3 is a
    # projection after algoKey, entityName, never a QFilter[] in the other overload.
    keyed_query = (owner == "QueryServiceHelper" and method == "query" and len(args) in {5, 6}
                   and text(resolve(args[2], declarations)).strip("'\" ") == "*")
    index = 2 if method == "queryDataSet" or keyed_query else 1
    if len(args) <= index + 1:
        return False
    fields = text(resolve(args[index], declarations)).strip("'\" ")
    filters = re.sub(r"\s+", "", text(resolve(args[index + 1], declarations)))
    if fields != "*" or filters not in {"null", "undefined", "[]", "newQFilter[0]", "newQFilter[]{}"}:
        return False
    # With an explicit top/limit, only a known unlimited value is a definite finding.
    return len(args) <= index + 3 or text(resolve(args[index + 3], declarations)) in {"0", "-1"}


def check_tree(filepath, lines, tree):
    if tree.root_node.has_error:
        node = next((n for n in walk(tree.root_node) if n.is_error or n.is_missing), tree.root_node)
        return [LintIssue(filepath, node.start_point[0] + 1, Severity.ERROR, "DATA-PARSE",
                          "无法解析源代码", "检查语法及目标文件类型后重新运行。")]
    names, statics = imports(tree.root_node)
    issues = []
    comments = {n.start_point[0]: n for n in walk(tree.root_node) if "comment" in n.type}
    # Only follow initializers of bindings whose values are stable in this source.
    assigned = {text(n.child_by_field_name("left")) for n in walk(tree.root_node)
                if n.type in {"assignment_expression", "augmented_assignment_expression"}}

    def check_scope(node, declarations, route_vars):
        if node.type in FUNCTION_TYPES | {"block", "class_body", "statement_block"}:
            declarations, route_vars = dict(declarations), set(route_vars)
        if node.type == "variable_declarator":
            value = node.child_by_field_name("value")
            name = text(node.child_by_field_name("name"))
            field = node.parent.type == "field_declaration"
            immutable = not field or bool(re.search(r"\bfinal\b", text(node.parent).split("=", 1)[0]))
            declarations[name] = value if immutable and name not in assigned else None
            if text(node.parent.child_by_field_name("type")) == "DBRoute" or re.match(r"DBRoute\s*\.", text(value)):
                route_vars.add(name)
        if node.type in {"formal_parameter", "required_parameter"}:
            declarations[text(node.child_by_field_name("name") or node.child_by_field_name("pattern"))] = None
            if text(node.child_by_field_name("type")).strip(": ") == "DBRoute":
                route_vars.add(text(node.child_by_field_name("name") or node.child_by_field_name("pattern")))
        if (node.type == "binary_expression" and node.parent.type != "binary_expression"
                and text(node.child_by_field_name("operator")) == "+"
                and re.search(r'"\s*(?:select|insert|update|delete|from|where)\b', text(node), re.I)
                and not fixed_sql_fragment(node, declarations)):
            row = node.start_point[0]
            issues.append(LintIssue(filepath, row + 1, Severity.ERROR, "STYLE-011",
                "SQL/KSQL 表达式含未绑定的动态片段", "将数据值作为查询参数传入。", lines[row].strip()))
        if node.type in CALL_TYPES:
            receiver, method, args = call_parts(node)
            owner = qualified_owner(receiver, method, names, statics)
            first = text(args[0]) if args else ""
            physical = (owner == "DB" and method in DB_METHODS or
                        owner == "QueryUtils" and method == "queryDataSet" and
                        (first in route_vars or first.startswith(("DBRoute.", "kd.bos.db.DBRoute."))))
            if owner == "QFilter" and method == "joinSQL":
                physical = True
            if owner == "QFilter" and method == "of" and args:
                physical = physical_filter(args[0], declarations)

            def add(rule, message, hint, severity=Severity.ERROR):
                row = node.start_point[0]
                issues.append(LintIssue(filepath, row + 1, severity, rule, message, hint, lines[row].strip()))

            if (method == "or" and names.get("QFilter", "QFilter") == "QFilter"
                    and accumulates_filter(node, receiver, args, declarations)):
                add("DATA-003", "分批条件通过 OR 累积到同一 QFilter，转译后单条 SQL 仍可能超限",
                    "检查最终 SQL 峰值、参数个数与单值长度。核实能否用原生关联或每批独立取数，保留权限、全局排序和分页。",
                    Severity.WARNING)
            if physical:
                # A reason and a trace/SDK reference apply only to the call immediately before the comment.
                row, col = node.end_point
                comment = comments.get(row)
                note = text(comment)
                before_note = (lines[row].encode()[col:comment.start_point[1]].strip()
                               if comment and comment.start_point[1] >= col else None)
                exception = re.fullmatch(r"//\s*cosmic-db-exception:\s*([^|\n]+)\|([^|\n]+)", note)
                if (before_note in {b"", b";", b") {", b"){", b");"} and exception
                        and all(part.strip().lower() not in {"", "...", "todo", "tbd", "待补", "无"} for part in exception.groups())):
                    add("DATA-EXCEPTION", "已记录本次底层 DB 调用的适用依据", note, Severity.INFO)
                else:
                    add("DATA-001", "业务代码直接使用物理 SQL", "读取用 QFilter、实体 OQL 或 Algo，写入沿用原保存或操作服务。极复杂例外仅在该调用末行标注 // cosmic-db-exception: 标准方案的限制 | 可复核依据")
            if is_unbounded_projection(owner, method, args, declarations):
                add("DATA-002", "查询无范围且读取全部字段", "传入适用的实体过滤，投影必要字段。业务需读全量时保留完整结果并分批取数。")
            if method in READS.get(owner, set()) | WRITES.get(owner, set()):
                loops = list(loop_context(node))
                if loops and not all(bound_batch(loop, args, declarations) for loop in loops):
                    if not (len(loops) == 1 and owner == "QueryServiceHelper"
                            and keyset_page(node, loops[0], method, args, declarations)):
                        add("STYLE-015", "逐行调用平台查询或写入服务",
                            "去重关联键后按批查询，保留权限、日期和基础资料控制。写入沿用原操作和事务边界。")
        for child in node.named_children:
            check_scope(child, declarations, route_vars)

    check_scope(tree.root_node, {}, set())
    return issues


def check_script(filepath, lines):
    import tree_sitter
    import tree_sitter_typescript
    language = tree_sitter.Language(tree_sitter_typescript.language_typescript())
    tree = tree_sitter.Parser(language).parse("\n".join(lines).encode())
    return check_tree(filepath, lines, tree)
