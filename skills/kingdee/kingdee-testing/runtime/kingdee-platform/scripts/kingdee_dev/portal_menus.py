"""Native menu editor and independent design/runtime readback."""
from importlib import import_module
import json
import re

from database import cursor
from dts_transport import objects
from operation_routes import read_entity_bindings
from portal_ops import app_data, confirm_prompt, emit, ensure_owner, read_app, require, session, unique, values
from records_forms import selection


def menu_snapshot(args):
    menu = import_module("kingdee-menu")
    with cursor() as query:
        plan = menu.inspect(query, args)
        app = menu.one(query, menu.APP_SQL, args.app, "应用编码")
        design = menu.design_menus(app["design"], plan["form"])
        menu.attach_paths(design, app["id"])
        query.execute(menu.RUNTIME_SQL, (args.app,))
        runtime = [dict(row) for row in query.fetchall()]
        require(len(runtime) <= 2000, "应用运行态菜单超过查询上限")
        menu.attach_paths(runtime, app["runtime_id"] or app["id"])
    require(plan["form"]["app"] == args.app, "仅处理指定应用自身的表单")
    if args.mode in ("preview", "mount") and not plan["target"]["exact"]:
        target = plan["target"]
        siblings = [node for node in design if node["parent_id"] == target["parent_id"]
                    and not (node["form"] == "bas_appstarted" and not node["visible"])]
        occupied = {node["seq"] for node in siblings}
        requested = args.sequence
        sequence = requested if requested is not None else max(occupied | {0}) + 1
        require(0 <= sequence <= 32767 and sequence not in occupied,
                "菜单顺序超出平台范围或已占用，请用 --sequence 指定可用顺序")
        target["seq"] = sequence
    return plan, design, runtime


def menu_tree(portal, app):
    return portal.child(portal.app_list(), "goto_menumanager", app_data(app), "bos_devp_appmenu")


def select_tree(portal, page, response, key, *, identifier, name, parent=None):
    node = unique((x for x in objects(response) if x.get("id") == identifier and x.get("text") == name
                   and "parentid" in x and (parent is None or x["parentid"] == parent)), "目标树节点")
    chosen = {k: node[k] for k in ("id", "text", "parentid")}
    chosen["isParent"] = bool(node.get("children") or node.get("isParent") or node.get("leaf") is False)
    post = [{key: {"focus": chosen, "selNodes": [chosen]}}, []]
    return portal.action(page, key, "treeNodeClick", [node["parentid"], identifier], post), post


def pick_form(portal, editor, app, form, control="formname"):
    picker, loaded = portal.child_form(portal.click(editor, control), "bos_devp_formtreelistf7")
    select_tree(portal, picker, loaded, "treeview", identifier=app["id"], name=app["name"], parent=app["cloud_id"])
    searched = portal.action(picker, "filtercontainerap", "commonSearch",
                             [[{"FieldName": ["number", "name"], "Value": [form["code"]]}], [], "bos_formmeta"],
                             [{"filtercontainerap": {"triggerSearch": True}}, []])
    grids = [x for x in objects(searched) if isinstance(x.get("dataindex"), dict)
             and {"rk", "number", "name", "bos_formmeta_id"} <= x["dataindex"].keys()
             and isinstance(x.get("rows"), list)]
    grid = unique(grids, "表单选择列表")
    cols = grid["dataindex"]
    row = unique((r for r in grid["rows"] if r[cols["number"]] == form["code"]), "目标表单")
    require((str(row[cols["bos_formmeta_id"]]), row[cols["name"]]) == (form["id"], form["name"]),
            "F7 表单名称或内码不匹配")
    post = selection(row, cols, {"id": form["id"], "number": form["code"]}, picker=True)
    portal.action(picker, "billlistap", "entryRowClick", [row[0]], post)
    bound = values(portal.click(picker, "btnok", post))
    require(bound.get(control) == form["name"] and bound.get(control.removesuffix("name") + "id", form["id"]) == form["id"],
            "编辑器未回显所选表单")
    return bound


def menu_mount(args, app, before, portal):
    plan, _, _ = before
    form, target = plan["form"], plan["target"]
    require(not target["exact"] and not plan["design"] and not plan["runtime"], "已有同名路径或同表单菜单")
    require(form["enabled"] and form["published"] and form["parameter_type"], "目标表单须启用、已发布且有打开类型")
    require(app["visible"] == app["runtime_visible"] == "1", "菜单预填前应用须可见")
    page, loaded = menu_tree(portal, app)
    parents = [node for node in before[1] if node["id"] == target["parent_id"]]
    parent_name = unique(parents, "父菜单")["name"] if parents else app["name"]
    _, post = select_tree(portal, page, loaded, "menutreeview", identifier=target["parent_id"], name=parent_name)
    editor, state = portal.child_form(portal.click(page, "btnnewson", post), "bos_devp_appmenumeta")
    initial = values(state)
    require(initial.get("parentmenuid", target["parent_id"]) == target["parent_id"], "菜单编辑器的父节点与预填不符")
    picked = pick_form(portal, editor, app, form)
    fields = {"menuname": {"zh_CN": target["name"]}, "menuseq": target["seq"],
              "parametertype": form["parameter_type"]}
    actual = {**initial, **picked, **values(portal.update(editor, fields))}
    require(actual.get("menuname") in (fields["menuname"], target["name"])
            and str(actual.get("menuseq")) == str(target["seq"])
            and actual.get("parametertype") == form["parameter_type"], "菜单名称、顺序或打开类型未回显")
    emit("menu-mount-preview", app=app["code"], form=form["code"], path=target["path"], sequence=target["seq"],
         parameter_type=form["parameter_type"])
    if args.mode == "preview" or not args.apply:
        return
    require(read_app(args.app) == app and menu_snapshot(args) == before, "应用、菜单或表单在提交前变化")
    received = attempt(lambda: portal.click(editor, "confirm"))
    after = menu_snapshot(args)
    added = verified_menu(after[0])
    unchanged = all(selected["seq"] == target["seq"] and [r for r in new if r["id"] != selected["id"]] == old
                    for old, new, selected in zip(before[1:], after[1:], added))
    emit("menu-mount-readback", response_received=received, passed=unchanged,
         design=added[0], runtime=added[1])
    require(unchanged, "新菜单顺序或保留菜单回读不一致，请检查回读结果")


def verified_menu(plan):
    path = plan["target"]["path"][1:]
    result = []
    for mode in ("design", "runtime"):
        result.append(unique((m for m in plan[mode] if m["path"] == path), f"{mode} 完整路径"))
    design, runtime = result
    require(design["path_visible"] and design["id"] == runtime["id"]
            and all(r["parameter_type"] == plan["form"]["parameter_type"] for r in result),
            "菜单设计态和运行态身份、可见性或打开类型不一致")
    return design, runtime


def attempt(call):
    try:
        call()
    except (ValueError, OSError):
        return False
    return True


def menu_delete_prompt(reply, name):
    prompt = unique((item for item in objects(reply) if item.get("id") == "deleteNodeCallBack"), "删除菜单确认")
    # 部分版本在名称两侧各加一个空格。名称内部空格也属于菜单标识。
    expected = (f"确认要删除{name}吗？", f"确认要删除 {name} 吗？")
    require(prompt.get("msg") in expected, "删除确认与目标菜单名称不一致")
    return prompt


def remove_menu(args, app, before, portal):
    design, _ = verified_menu(before[0])
    require(design["id"] == args.id and app["version"] == args.revision, "菜单内码或应用版本不匹配")
    require(not any(m["parent_id"] == args.id for rows in before[1:] for m in rows), "仅支持删除无子节点的菜单")
    page, loaded = menu_tree(portal, app)
    _, post = select_tree(portal, page, loaded, "menutreeview", identifier=args.id, name=design["name"],
                          parent=design["parent_id"])
    reply = portal.click(page, "btndelete", post)
    prompt = menu_delete_prompt(reply, design["name"])
    emit("menu-remove-preview", app=app["code"], menu=design)
    if not args.apply:
        return
    require(read_app(args.app) == app and menu_snapshot(args) == before, "菜单在预检后发生变化")
    received = attempt(lambda: portal.action(page, "", "afterConfirm", [prompt["id"], 6, prompt.get("callbackValue") or ""], post))
    after = menu_snapshot(args)
    passed = all([r for r in old if r["id"] != args.id] == new for old, new in zip(before[1:], after[1:]))
    emit("menu-remove-readback", response_received=received, passed=passed, id=args.id)
    require(passed, "菜单或兄弟节点回读不匹配，请查看原平台操作")


def open_menu(args, app, plan, portal):
    _, runtime = verified_menu(plan)
    require(app["visible"] == app["runtime_visible"] == "1" and app["status"] == app["runtime_status"] == "2",
            "菜单打开需应用在设计态和运行态均可见且启用")
    raw = json.loads((runtime["parameters"] or "").strip() or "{}")
    require(isinstance(raw, dict) and raw.get("billFormId", args.form) == args.form, "菜单表单路由与指定对象不同")
    with cursor() as query:
        binding = read_entity_bindings(query, {args.form}).get(args.form)
    require(binding, "表单没有可读的运行期应用路由")
    mode = runtime["parameter_type"]
    if mode == "ListShowParameter":
        params = {"formId": binding["form"], "billFormId": args.form, "type": "list"}
    else:
        require(mode in ("FormShowParameter", "ReportShowParameter"), "运行菜单的打开类型未支持")
        params = {"formId": args.form}
        if mode == "ReportShowParameter":
            params["type"] = "report"
    require(raw.get("formId", params["formId"]) == params["formId"], "运行菜单指定了不一致的显示表单")
    require(not (set(raw) - {"formId", "billFormId", "type", "caption", "appId"}), "菜单含需由原入口处理的自定义参数")
    cfg = portal.client.open(params, expect_app=binding["app"])
    page = cfg["pageId"]
    portal.pages.append((page, binding["app"]))
    portal.action(page, "", "loadData", app_id=binding["app"])
    emit("menu-open", app=args.app, id=runtime["id"], form=args.form, path=runtime["path"],
         status="native_route_loaded")


def refresh_menu_cache(args):
    with session(args.timeout) as portal:
        page = portal.app_list()
        result = portal.action(page, "bizcustomlistap", "itemClick", [{}, "cleanappcache"])
        prompt = confirm_prompt(result, "cleanappcache", "确认要清理应用元数据缓存吗？")
        emit("menu-refresh-preview", scope="environment", cache="app-metadata-and-user-menu")
        if args.apply:
            require(args.approval_ref and args.approval_ref.strip(), "全环境缓存刷新须有相应授权依据")
            reply = portal.action(page, "", "afterConfirm", [prompt["id"], 6, prompt.get("callbackValue") or ""], [{}, []])
            require(reply == [], "刷新响应未确认，请先检查原操作和运行菜单")
            emit("menu-refresh-request", scope="environment", status="accepted")
    return 0


def run_menu(args):
    if args.mode == "refresh":
        return refresh_menu_cache(args)
    app = read_app(args.app)
    require(app and app["cloud"] == args.cloud, "目标业务应用或云不匹配")
    before = menu_snapshot(args)
    if args.mode == "show":
        emit("menu-show", **before[0], revision=app["version"])
        return 0
    with session(args.timeout) as portal:
        if args.mode == "open":
            open_menu(args, app, before[0], portal)
        else:
            ensure_owner(portal, app)
            if args.mode == "remove":
                remove_menu(args, app, before, portal)
            else:
                menu_mount(args, app, before, portal)
    return 0


def add_menu_command(commands):
    parser = commands.add_parser("menu", help="原生菜单预填、挂载、运行路由、刷新及移除")
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("show", "preview", "mount", "open", "remove", "refresh"):
        action = modes.add_parser(mode)
        action.set_defaults(handler=run_menu, verify_timeout=0)
        action.add_argument("--timeout", type=int, default=75)
        if mode == "refresh":
            action.add_argument("--approval-ref", help="本环境应用元数据与用户菜单缓存刷新授权")
        else:
            action.add_argument("form")
            action.add_argument("--app", required=True)
            action.add_argument("--cloud", required=True)
            action.add_argument("--parent", default="", help="以 / 分隔的父菜单路径，默认应用根")
            action.add_argument("--name", help="菜单名称，默认为表单名称")
        if mode in ("mount", "remove", "refresh"):
            action.add_argument("--apply", action="store_true")
        if mode in ("preview", "mount"):
            action.add_argument("--sequence", type=int, help="同级中未占用的菜单顺序，默认接在业务菜单后")
        if mode == "remove":
            action.add_argument("--id", required=True)
            action.add_argument("--revision", required=True)
