"""Read integration menu paths and form identifiers from DEV runtime metadata."""
import json
import re
from xml.etree import ElementTree

from database import cursor
from integrationobjects import add_integration_object_command
from integration_tools import add_integration_tools_command
from runner import invoke


GROUPS = ("集成元数据", "数据集成", "API集成", "服务编排", "消息集成", "数据治理", "集成工具")


def add_integration_management_commands(commands):
    add_integration_object_command(commands)
    add_integration_tools_command(commands)


def integration_menu(group=None):
    groups = [group] if group else list(GROUPS)
    with cursor() as query:
        query.execute("""
            WITH RECURSIVE menus AS (
                SELECT m.fid::text AS id, m.fparentid::text AS parent,
                       trim(l.fname) AS name, trim(m.fformid) AS form, m.fopentype AS open_type,
                       trim(m.fparamtype) AS parameter_type, trim(m.fparams) AS params, m.fseq
                FROM public.t_meta_menuruntime m
                JOIN public.t_meta_menuruntime_l l ON l.fid = m.fid AND l.flocaleid = 'zh_CN'
                WHERE m.fappid = 'iscb'
            ), roots AS (
                SELECT parent FROM menus WHERE name = ANY(%s)
                GROUP BY parent HAVING count(DISTINCT name) = %s
            ), tree AS (
                SELECT m.id, m.name AS root, ARRAY[m.name] AS path, m.form, m.open_type, m.parameter_type, m.params,
                       ARRAY[m.id] AS visited, ARRAY[m.fseq] AS ordering
                FROM menus m JOIN roots r ON r.parent = m.parent
                WHERE m.name = ANY(%s)
                UNION ALL
                SELECT m.id, t.root, t.path || m.name, m.form, m.open_type, m.parameter_type, m.params,
                       t.visited || m.id, t.ordering || m.fseq
                FROM menus m JOIN tree t ON t.id = m.parent
                WHERE NOT m.id = ANY(t.visited)
            )
            SELECT root, path, nullif(form, '') AS form, open_type, parameter_type, params
            FROM tree ORDER BY ordering, path
        """, (list(GROUPS), len(GROUPS), groups))
        rows = query.fetchall()
    if not set(groups).issubset({row["root"] for row in rows}):
        raise ValueError("目标环境集成管理菜单中缺少目标分组")
    return [menu_entry(dict(row)) for row in rows]


def menu_entry(row):
    raw = row.pop("params")
    parameter_type = row.pop("parameter_type")
    if not row["form"]:
        return row
    options = json.loads(raw) if raw else {}
    form, bill = options.get("formId"), options.get("billFormId")
    if any(value and not re.fullmatch(r"[A-Za-z0-9_]+", value) for value in (form, bill)):
        raise ValueError("DEV 菜单包含无法校验的表单标识")
    if parameter_type == "ListShowParameter":
        row["entry"] = {"form": form or "bos_templatetreelist", "bill": bill or row["form"]}
    else:
        row["entry"] = {"form": form or row["form"]}
    parameters = {key: value for key, value in options.items() if key not in {"formId", "billFormId"}}
    if parameters:
        row["entry"]["parameters"] = parameters
    return row


def application_menu(app):
    with cursor() as query:
        query.execute("""
            WITH RECURSIVE menus AS (
                SELECT m.fid::text AS id, m.fparentid::text AS parent, trim(l.fname) AS name,
                       trim(m.fformid) AS form, m.fopentype AS open_type, trim(m.fparamtype) AS parameter_type,
                       trim(m.fparams) AS params, m.fseq
                FROM public.t_meta_menuruntime m
                JOIN public.t_meta_menuruntime_l l ON l.fid = m.fid AND l.flocaleid = 'zh_CN'
                WHERE m.fappid = %s
            ), tree AS (
                SELECT m.id, m.name AS root, ARRAY[m.name] AS path, m.form, m.open_type,
                       m.parameter_type, m.params, ARRAY[m.id] AS visited, ARRAY[m.fseq] AS ordering
                FROM menus m LEFT JOIN menus p ON p.id = m.parent WHERE p.id IS NULL
                UNION ALL
                SELECT m.id, t.root, t.path || m.name, m.form, m.open_type, m.parameter_type, m.params,
                       t.visited || m.id, t.ordering || m.fseq
                FROM menus m JOIN tree t ON t.id = m.parent WHERE NOT m.id = ANY(t.visited)
            )
            SELECT root, path, nullif(form, '') AS form, open_type, parameter_type, params
            FROM tree ORDER BY ordering, path
        """, (app,))
        rows = query.fetchall()
    if not rows:
        raise ValueError("目标应用没有运行期菜单")
    return [menu_entry(dict(row)) for row in rows]


def form_contracts(codes):
    with cursor() as query:
        query.execute("""
            SELECT fnumber AS code, fmodeltype, fversion::text AS version, fdata FROM public.t_meta_formdesign
            WHERE fnumber = ANY(%s)
        """, (list(codes),))
        rows = query.fetchall()
    contracts = {}
    for row in rows:
        if row["code"] in contracts:
            raise ValueError(f"目标表单设计记录没有唯一匹配：{row['code']}")
        contracts[row["code"]] = parse_form_contract(row)
    return contracts


def form_contract(code):
    contract = form_contracts([code]).get(code)
    if contract is None:
        raise ValueError("目标表单设计记录没有唯一匹配")
    return contract


def parse_form_contract(row):
    root = ElementTree.fromstring(row["fdata"])
    actions, fields = [], []
    for node in root.iter():
        key = node.findtext("Key")
        if not key:
            continue
        label = node.findtext("Caption") or node.findtext("Name") or node.findtext("Text")
        if node.tag in {"BarItemAp", "DropdownItem", "ButtonAp"}:
            actions.append({"control": key, "label": label, "operation": node.findtext("OperationKey")})
        elif node.tag in {"FieldAp", "EntryFieldAp"}:
            fields.append({"key": key, "label": label, "entry": node.tag == "EntryFieldAp"})
    return {"model_type": row["fmodeltype"], "version": row["version"], "actions": actions, "fields": fields}


def list_integration_menu(args):
    def emit(data):
        print(json.dumps(data, ensure_ascii=False), flush=True)

    rows = application_menu(args.app) if getattr(args, "app", None) else integration_menu(args.group)
    if args.menu_path:
        rows = [row for row in rows if "/".join(row["path"]) == args.menu_path]
    if args.form:
        rows = [row for row in rows if row["form"] == args.form]
    entries = [row for row in rows if row["form"]]
    if not entries:
        raise ValueError("没有匹配的菜单功能。请核对完整菜单路径和表单标识")
    missing = []
    if args.form or args.menu_path or args.contracts:
        contracts = form_contracts({row["form"] for row in entries})
        for row in entries:
            row["contract"] = contracts.get(row["form"])
            if row["contract"] is None:
                missing.append(row["path"])
    if (args.form or args.menu_path) and len(entries) == 1:
        emit(entries[0])
    else:
        emit({"groups": len({row["root"] for row in rows}), "entries": len(entries), "menus": rows,
              "missing_design_contracts": missing})
    if args.check_platform:
        events = invoke("integration-menu-check", args.timeout, context={
            "entries": [{"resource": row["form"], "menu": row["path"], **row["entry"]} for row in entries],
        })
        summary = next((event for event in events if event["step"] == "integration-menu-checked"), None)
        if not summary or summary["failed"]:
            return 1
    return int(bool(missing))
