#!/usr/bin/env python3
"""查询苍穹应用菜单，或在所选环境按方案挂载菜单。"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from xml.etree import ElementTree


sys.path.insert(0, str(Path(__file__).resolve().with_name("kingdee_dev")))
import environment
from database import connect_database, database_errors, platform_settings
from runner import browser_executable
from platform_auth import BROWSER_SESSION_SCRIPT, browser_session_cache, known_browser_user
from operation_routes import read_entity_bindings
from database import cursor as metadata_cursor

BROWSER_SCRIPT = Path(__file__).with_suffix(".mjs")
PAGE_MODES = {
    "BillFormModel": ("列表", "ListShowParameter"),
    "BalanceModel": ("列表", "ListShowParameter"),
    "BaseFormModel": ("列表", "ListShowParameter"),
    "ReportFormModel": ("报表", "ReportShowParameter"),
    "DynamicFormModel": ("动态表单", "FormShowParameter"),
    "MobileFormModel": ("移动表单", "MobileFormShowParameter"),
}

FORM_SQL = """
SELECT f.fnumber AS code, f.fid AS id,
       coalesce(l.fname, f.fnumber) AS name, a.fnumber AS app,
       f.fmodeltype AS model, t.fnumber AS entity,
       f.fenabled = '1' AS enabled,
       EXISTS (SELECT 1 FROM public.t_meta_form r
               WHERE r.fnumber = f.fnumber AND r.fkey = f.fnumber AND r.ftype = 1) AS published
FROM public.t_meta_formdesign f
LEFT JOIN public.t_meta_formdesign_l l ON l.fid = f.fid AND l.flocaleid = 'zh_CN'
LEFT JOIN public.t_meta_bizapp a ON a.fid = f.fbizappid
LEFT JOIN public.t_meta_entitydesign t ON t.fid = f.fentityid
WHERE f.fnumber = %s
LIMIT 2
"""

APP_SQL = """
SELECT a.fid AS id, a.fnumber AS code, coalesce(l.fname, a.fnumber) AS name,
       lc.fname AS cloud_name, a.fdata AS design,
       r.fid AS runtime_id, r.fvisible AS runtime_visible
FROM public.t_meta_bizapp a
LEFT JOIN public.t_meta_bizapp_l l ON l.fid = a.fid AND l.flocaleid = 'zh_CN'
LEFT JOIN public.t_meta_bizcloud_l lc ON lc.fid = a.fbizcloudid AND lc.flocaleid = 'zh_CN'
LEFT JOIN public.t_meta_appruntime r ON r.fappid = a.fnumber
WHERE a.fnumber = %s
LIMIT 2
"""

RUNTIME_SQL = """
SELECT m.fid AS id, m.fparentid AS parent_id, btrim(m.fformid) AS form,
       coalesce(nullif(btrim(l.fname), ''), nullif(btrim(m.fformid), '')) AS name,
       m.fseq AS seq, nullif(btrim(m.fpermission), '') AS permission,
       m.fopentype AS open_type, m.fmenutype AS menu_type,
       nullif(btrim(m.fparamtype), '') AS parameter_type, m.fparams AS parameters,
       l.fdescription AS description
FROM public.t_meta_menuruntime m
LEFT JOIN public.t_meta_menuruntime_l l ON l.fid = m.fid AND l.flocaleid = 'zh_CN'
WHERE m.fappid = %s
ORDER BY m.fseq, m.fid
LIMIT 2001
"""


def one(cursor, sql, value, label):
    cursor.execute(sql, (value,))
    rows = cursor.fetchall()
    if len(rows) != 1:
        raise ValueError(f"{label} {value} 命中 {len(rows)} 条，要求唯一")
    return dict(rows[0])


def design_menus(xml, form):
    menus = []
    for node in ElementTree.fromstring(xml).findall("./AppMenus/AppMenuElement"):
        get = node.findtext
        menus.append({
            "id": get("Id", ""), "parent_id": get("ParentId", ""),
            "form": get("FormNumber", "") or (form["code"] if get("FormId") == form["id"] else ""),
            "name": get("Name", ""), "seq": int(get("Seq") or 0),
            "visible": get("Visible") == "true", "permission": get("Permission"),
            "open_type": get("OpenType"), "menu_type": get("MenuType"),
            "parameter_type": get("ParameterType"),
            "parameters": get("Parameter"), "caption": get("Caption"), "description": get("Description"),
        })
    return menus


def attach_paths(menus, root):
    by_id = {menu["id"]: menu for menu in menus}
    if len(by_id) != len(menus):
        raise ValueError("应用内存在重复菜单 ID")
    for menu in menus:
        lineage = []
        current = menu
        seen = set()
        while current and current["id"] not in seen:
            lineage.append(current)
            seen.add(current["id"])
            if current["parent_id"] == root:
                menu["path"] = [node["name"] for node in reversed(lineage)]
                if "visible" in menu:
                    menu["path_visible"] = all(node["visible"] for node in lineage)
                break
            current = by_id.get(current["parent_id"])
        else:
            menu["path"] = None


def lookup_runtime(cursor, label, app_code=None, parent=None):
    """Resolve the exact Chinese menu caption in the runtime tree, never modify the design."""
    if not label.strip():
        raise ValueError("运行菜单名称不能为空")
    sql = """
        SELECT DISTINCT r.fappid AS code, r.fid AS runtime_id,
               coalesce(al.fname, r.fappid) AS name, r.fvisible AS runtime_visible
        FROM public.t_meta_menuruntime_l ml
        JOIN public.t_meta_menuruntime m ON m.fid = ml.fid
        JOIN public.t_meta_appruntime r ON r.fappid = m.fappid
        JOIN public.t_meta_bizapp a ON a.fnumber = r.fappid
        LEFT JOIN public.t_meta_bizapp_l al ON al.fid = a.fid AND al.flocaleid = 'zh_CN'
        WHERE ml.flocaleid = 'zh_CN' AND btrim(ml.fname) = %s AND btrim(m.fformid) <> ''
    """
    params = [label.strip()]
    if app_code is not None:
        sql += " AND r.fappid = %s"
        params.append(app_code)
    cursor.execute(sql + " ORDER BY code LIMIT 21", params)
    apps = cursor.fetchall()
    if not apps and parent is None:
        # A form title can differ from the runtime caption. Hints never authorize navigation.
        cursor.execute("""
            SELECT DISTINCT m.fappid AS app, f.fnumber AS form, btrim(ml.fname) AS name
            FROM public.t_meta_formdesign_l fl
            JOIN public.t_meta_formdesign f ON f.fid = fl.fid
            JOIN public.t_meta_menuruntime m ON m.fformid = f.fnumber
            JOIN public.t_meta_menuruntime_l ml ON ml.fid = m.fid AND ml.flocaleid = 'zh_CN'
            JOIN public.t_meta_appruntime a ON a.fappid = m.fappid AND a.fvisible = '1'
            WHERE fl.flocaleid = 'zh_CN' AND btrim(fl.fname) = %s AND btrim(ml.fname) <> ''
              AND (%s IS NULL OR m.fappid = %s)
            ORDER BY app, form, name LIMIT 21
        """, (label.strip(), app_code, app_code))
        return [], cursor.fetchall()
    if len(apps) > 20:
        raise ValueError("同名菜单超过 20 个应用，请用 --app 指定应用")
    matches = []
    for app in apps:
        cursor.execute(RUNTIME_SQL, (app["code"],))
        rows = [dict(row) for row in cursor.fetchall()]
        if len(rows) > 2000:
            raise ValueError("应用运行菜单超过查询上限 2000 项")
        attach_paths(rows, app["runtime_id"])
        for row in rows:
            if not row["form"] or row["name"] != params[0]:
                continue
            path = row["path"]
            if parent is not None and (not path or "/".join(path[:-1]) != parent):
                continue
            matches.append({"app": app["code"], "appName": app["name"], "path": path,
                            "appVisible": app["runtime_visible"] == "1",
                            "form": row["form"], "menuId": row["id"]})
    return matches, []


def lookup_menu(conn, args):
    from psycopg2.extras import RealDictCursor

    with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SET LOCAL statement_timeout = '8s'")
        matches, hints = lookup_runtime(cursor, args.form, args.app, args.parent)
    result = {"matches": matches}
    if hints:
        result.update(formMenus=hints[:20], truncated=len(hints) > 20)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if hints:
        raise ValueError("同名表单另有运行菜单，请核对 formMenus 后用实际菜单名查询。未打开页面")
    if not matches:
        raise ValueError("当前环境未找到同名运行菜单，请核对名称、应用及父路径")
    if not args.open:
        return 0
    if len(matches) != 1:
        raise ValueError("运行菜单不唯一，请用 --app、--parent 定位")
    item = matches[0]
    if not item["appVisible"] or not item["path"]:
        raise ValueError("应用不可见或菜单路径不完整，未打开页面")
    # Bind navigation to the same runtime ID and path after resolving the label.
    plan = {"app": {"code": item["app"], "name": item["appName"]},
            "form": {"code": item["form"]},
            "runtime": [{"id": item["menuId"], "path": item["path"]}]}
    return execute(conn, args, plan)


def inspect(cursor, args):
    form = one(cursor, FORM_SQL, args.form, "表单标识")
    app = one(cursor, APP_SQL, args.app or form["app"], "应用编码")
    owner = app if app["code"] == form["app"] else one(cursor, APP_SQL, form["app"], "表单所属应用")
    form["app_name"] = owner["name"]
    form["cloud_name"] = owner["cloud_name"]
    form["page_mode"], form["parameter_type"] = PAGE_MODES.get(form["model"], (None, None))
    design = design_menus(app.pop("design"), form)
    cursor.execute(RUNTIME_SQL, (app["code"],))
    runtime = [dict(row) for row in cursor.fetchall()]
    if len(runtime) > 2000:
        raise ValueError("应用运行菜单超过查询上限 2000 项")
    attach_paths(design, app["id"])
    attach_paths(runtime, app["runtime_id"] or app["id"])
    plan = {"app": app, "form": form}
    for key, menus in (("design", design), ("runtime", runtime)):
        plan[key] = [menu for menu in menus if menu["form"] == form["code"]]
    if args.parent is not None:
        parent_path = args.parent.split("/") if args.parent else []
        candidates = [menu for menu in design if menu["path"] == parent_path]
        if parent_path and len(candidates) != 1:
            raise ValueError(f"父菜单路径须唯一。匹配数 {len(candidates)}")
        if candidates and (candidates[0]["form"] or not candidates[0]["path_visible"]):
            raise ValueError("父菜单须为可见的分组")
        parent_id = candidates[0]["id"] if candidates else app["id"]
        siblings = [menu for menu in design if menu["parent_id"] == parent_id]
        name = args.name or form["name"]
        plan["target"] = {
            "path": [app["name"], *parent_path, name], "parent_path": parent_path,
            "parent_id": parent_id, "name": name,
            "seq": max((menu["seq"] for menu in siblings), default=0) + 1,
            "exact": [menu for menu in siblings if menu["name"] == name],
        }
    return plan


def read_plan(conn, args):
    from psycopg2.extras import RealDictCursor

    with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SET LOCAL statement_timeout = '8s'")
        return inspect(cursor, args)


def run_browser(plan, mode, menu=None, *, task_space=None):
    _, origin, account = platform_settings()
    task_space = environment.task_space(task_space)
    executable = browser_executable()
    inputs = {"environment": environment.selected, "expectedUser": known_browser_user(origin, account),
               "mode": mode, "plan": plan, "menu": menu, "base": f"{origin}/ierp/", "account": account}
    if task_space is not None:
        inputs["taskSpaceId"] = task_space
    if mode == "refresh":
        with metadata_cursor() as query:
            binding = read_entity_bindings(query, {"bos_devportal_bizapplist"}).get("bos_devportal_bizapplist")
        if not binding:
            raise ValueError("开发平台应用列表没有已登记的应用路由")
        inputs["portalApp"] = binding["app"]
    source = BROWSER_SESSION_SCRIPT.read_text(encoding="utf-8") + "\n" + BROWSER_SCRIPT.read_text(encoding="utf-8")

    def run():
        script = f"const input = {json.dumps(inputs, ensure_ascii=True)};\n" + source
        result = subprocess.run([str(executable), "nodejs"], input=script, text=True, capture_output=True, check=False)
        missing = "KINGDEE_PLATFORM_SESSION_REQUIRED" in result.stdout.splitlines()
        for line in result.stdout.splitlines():
            if line != "KINGDEE_PLATFORM_SESSION_REQUIRED":
                print(line)
        if result.stderr and not missing:
            print(result.stderr, file=sys.stderr, end="")
        return result.returncode, missing

    status, missing = run()
    if status and missing:
        if task_space is not None:
            raise ValueError("指定任务空间未通过登录校验，未重登或接管其他会话。请核对当前空间和登录状态")
        inputs["browserSession"] = browser_session_cache(origin, account)
        status, _ = run()
    return status


def matching_runtime(plan, target):
    return [
        menu for menu in plan["runtime"]
        if menu["path"] and (target is None or menu["path"] == target["path"][1:])
    ]


def verify_mount(conn, args):
    for attempt in range(5):
        if attempt:
            time.sleep(1)
        plan = read_plan(conn, args)
        target = plan["target"]
        runtime = matching_runtime(plan, target)
        design = [menu for menu in target["exact"] if menu["path_visible"] and menu["form"] == args.form]
        if len(runtime) != 1 or len(design) != 1 or runtime[0]["id"] != design[0]["id"]:
            continue
        expected = plan["form"]["parameter_type"]
        if expected and (design[0]["parameter_type"], runtime[0]["parameter_type"]) != (expected, expected):
            raise ValueError("已保存菜单，但设计态或运行态的打开页面类型与目标不一致")
        return plan
    raise ValueError("尚未回读到设计态与运行态一致的菜单。请先查询当前状态再重试")


def lock_app(cursor, app_code):
    cursor.execute("SET LOCAL statement_timeout = '8s'")
    cursor.execute("SET LOCAL lock_timeout = '2s'")
    return one(cursor, "SELECT fid, fdata FROM public.t_meta_bizapp WHERE fnumber = %s FOR UPDATE",
               app_code, "SQL 操作目标应用")


def write_app_xml(cursor, app_code, locked, candidate):
    cursor.execute(
        "UPDATE public.t_meta_bizapp SET fdata = %s, fmodifydate = clock_timestamp() "
        "WHERE fid = %s AND fnumber = %s AND fdata = %s",
        (candidate, locked["fid"], app_code, locked["fdata"]),
    )
    if cursor.rowcount != 1:
        raise ValueError("应用设计态已变化，事务已取消")


def sql_mount(conn, args):
    from psycopg2.extras import RealDictCursor

    menu_id, locale_id = args.mount_sql
    conn.set_session(readonly=False)
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            locked = lock_app(cursor, args.app)
            plan = inspect(cursor, args)
            form, target = plan["form"], plan["target"]
            if form["parameter_type"] == "MobileFormShowParameter":
                raise ValueError("移动工作台须使用原生菜单编辑器挂载")
            if target["exact"] or not form["enabled"] or not form["published"] or not form["parameter_type"]:
                raise ValueError("目标菜单须为空位，且表单已启用、有 PC 运行态和可用的打开页面类型")
            if plan["app"]["runtime_visible"] != "1":
                raise ValueError("目标应用当前没有可见的运行态")
            xml = locked["fdata"]
            app_menus = ElementTree.fromstring(xml).findall("./AppMenus/AppMenuElement")
            if any(node.findtext("Id") == menu_id for node in app_menus):
                raise ValueError("菜单 ID 已在应用设计态使用")
            if xml.count("  </AppMenus>") != 1:
                raise ValueError("应用设计 XML 缺少唯一 AppMenus 节点")
            cursor.execute(
                "SELECT EXISTS(SELECT 1 FROM public.t_meta_menuruntime WHERE fid = %s) "
                "OR EXISTS(SELECT 1 FROM public.t_meta_menuruntime_l WHERE fid = %s OR fpkid = %s) AS occupied",
                (menu_id, menu_id, locale_id),
            )
            if cursor.fetchone()["occupied"]:
                raise ValueError("预分配的菜单 ID 或中文行 ID 已在运行态使用")
            parameters = dict(args.entry_params)
            if args.caption:
                parameters["caption"] = {"zh_CN": args.caption}
            parameter_text = json.dumps(parameters, ensure_ascii=False, separators=(",", ":")) if parameters else ""
            vector, icon = "kdfont kdfont-tongyongtubiao3", "/icons/pc/application/tysj_48_48.png"
            node = ElementTree.Element("AppMenuElement")
            properties = {
                "Id": menu_id, "Number": secrets.token_hex(5), "Name": target["name"],
                "Description": args.description, "Seq": str(target["seq"]), "MenuType": "page",
                "FormId": form["id"], "FormNumber": form["code"], "FormName": form["name"],
                "ParentId": target["parent_id"], "OpenType": "MainNewTabPage",
                "ParameterType": form["parameter_type"], "Parameter": parameter_text,
                "Caption": args.caption, "Permission": args.permission,
                "Visible": "false" if args.hidden else "true", "VectorImage": vector, "IconShortcut": icon,
            }
            for key, value in properties.items():
                if value:
                    ElementTree.SubElement(node, key).text = value
            ElementTree.indent(node, space="  ", level=2)
            node_xml = "    " + ElementTree.tostring(node, encoding="unicode")
            candidate = xml.replace("  </AppMenus>", node_xml + "\n  </AppMenus>", 1)
            write_app_xml(cursor, args.app, locked, candidate)
            if not args.hidden:
                cursor.execute(
                    """
                    INSERT INTO public.t_meta_menuruntime
                      (fid, fseq, fappid, fformid, fparamtype, fparams, fopentype, fparentid,
                       fnavivector, fshortcuticon, ftimestamp, fdata, fpermission, fmenutype, flinkurl)
                    VALUES (%s,%s,%s,%s,%s,%s,'MainNewTabPage',%s,%s,%s,clock_timestamp(),%s,%s,'page',' ')
                    """,
                    (menu_id, target["seq"], args.app, form["code"], form["parameter_type"],
                     parameter_text or " ", target["parent_id"], vector, icon,
                     json.dumps({"naviVector": vector, "shortcutIcon": icon}), args.permission or " "),
                )
                cursor.execute(
                    "INSERT INTO public.t_meta_menuruntime_l "
                    "(fpkid,fid,flocaleid,fname,fdescription,fformname) VALUES (%s,%s,'zh_CN',%s,%s,%s)",
                    (locale_id, menu_id, target["name"], args.description, form["name"]),
                )
            result = inspect(cursor, args)
            design = result["target"]["exact"]
            runtime = matching_runtime(result, result["target"])
            if len(design) != 1 or design[0]["id"] != menu_id or design[0]["visible"] == args.hidden:
                raise ValueError("设计态回读不一致，挂载事务已取消")
            expected = [] if args.hidden else [menu_id]
            if [menu["id"] for menu in runtime] != expected:
                raise ValueError("运行态回读不一致，挂载事务已取消")
            return result
    finally:
        conn.set_session(readonly=True)


def sql_remove(conn, args):
    from psycopg2.extras import RealDictCursor

    menu_id = args.remove_sql
    conn.set_session(readonly=False)
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
            locked = lock_app(cursor, args.app)
            plan = inspect(cursor, args)
            target = plan["target"]
            if [(menu["id"], menu["form"]) for menu in target["exact"]] != [(menu_id, args.form)]:
                raise ValueError("设计态菜单的应用、路径、名称、表单和 ID 未唯一匹配，移除取消")
            xml = locked["fdata"]
            if any(menu["parent_id"] == menu_id for menu in design_menus(xml, plan["form"])):
                raise ValueError("目标菜单存在子菜单，移除取消")
            cursor.execute(
                "SELECT fappid, btrim(fformid) AS form, fparentid FROM public.t_meta_menuruntime "
                "WHERE fid = %s FOR UPDATE", (menu_id,),
            )
            runtime = cursor.fetchone()
            scope = {"fappid": args.app, "form": args.form, "fparentid": target["parent_id"]}
            if runtime and dict(runtime) != scope:
                raise ValueError("运行态菜单与指定范围不一致，移除取消")
            cursor.execute("SELECT EXISTS(SELECT 1 FROM public.t_meta_menuruntime WHERE fparentid = %s) AS has_children", (menu_id,))
            if cursor.fetchone()["has_children"]:
                raise ValueError("目标运行态菜单存在子菜单，移除取消")
            # Remove only the XML element written by the tool so sibling metadata is preserved byte for byte.
            blocks = re.finditer(r"^    <AppMenuElement>.*?^    </AppMenuElement>\r?\n", xml, re.M | re.S)
            matches = [block for block in blocks if ElementTree.fromstring(block[0]).findtext("Id") == menu_id]
            if len(matches) != 1:
                raise ValueError("无法唯一定位工具写入的菜单 XML，移除取消")
            block = matches[0]
            write_app_xml(cursor, args.app, locked, xml[:block.start()] + xml[block.end():])
            cursor.execute("DELETE FROM public.t_meta_menuruntime_l WHERE fid = %s", (menu_id,))
            if runtime:
                cursor.execute("DELETE FROM public.t_meta_menuruntime WHERE fid = %s", (menu_id,))
            result = inspect(cursor, args)
            if result["target"]["exact"] or any(row["id"] == menu_id for row in result["runtime"]):
                raise ValueError("移除后回读仍存在目标菜单，事务已取消")
            return result
    finally:
        conn.set_session(readonly=True)


def refresh_platform(plan, task_space=None):
    if run_browser(plan, "refresh", task_space=task_space):
        raise ValueError("平台缓存刷新未确认。请单独运行 --refresh，避免重复写入菜单")


def execute(conn, args, plan):
    space = getattr(args, "task_space", None)
    if args.refresh or args.preview or args.mount or args.mount_sql or args.remove_sql or args.open:
        space = environment.task_space(space)
    if args.refresh:
        refresh_platform(plan, space)
        return 0
    if not (args.preview or args.mount or args.mount_sql or args.remove_sql or args.open):
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    target = plan.get("target")
    if args.mount_sql:
        plan = sql_mount(conn, args)
        print(f"SQL 挂载已提交，菜单 ID {args.mount_sql[0]}", flush=True)
        refresh_platform(plan, space)
        target = plan["target"]
        if not args.hidden:
            plan = verify_mount(conn, args)
        print("已通过 SQL 挂载 " + " → ".join(target["path"]), flush=True)
    if args.remove_sql:
        plan = sql_remove(conn, args)
        print(f"SQL 移除已提交，菜单 ID {args.remove_sql}", flush=True)
        refresh_platform(plan, space)
        return 0
    if args.preview or args.mount:
        if target is None:
            raise ValueError("--preview 和 --mount 需要 --parent，应用根目录请传 --parent ''")
        if plan["form"]["parameter_type"] == "MobileFormShowParameter" and plan["form"]["app"] != plan["app"]["code"]:
            raise ValueError("移动工作台须属于目标应用")
        if not plan["form"]["enabled"] or not plan["form"]["published"]:
            raise ValueError("目标表单须已启用且有 PC 运行态")
        if not plan["app"]["runtime_id"] or plan["app"]["runtime_visible"] != "1":
            raise ValueError("挂载应用当前没有可见的运行态")
        existing = target["exact"]
        if len(existing) > 1 or (existing and existing[0]["form"] != plan["form"]["code"]):
            raise ValueError("目标路径已有同名菜单，无法唯一绑定到本表单")
        if existing and (not existing[0]["path_visible"] or not matching_runtime(plan, target)):
            raise ValueError("同名菜单已在设计态配置，请核对可见性和发布状态")
        if existing:
            plan = verify_mount(conn, args)
        if not existing:
            code = run_browser(plan, "preview" if args.preview else "mount", task_space=space)
            if args.preview:
                return code
            plan = verify_mount(conn, args)
            target = plan["target"]
        print("已找到菜单 " + " → ".join(target["path"]), flush=True)
    if args.open:
        paths = matching_runtime(plan, target)
        if len(paths) != 1:
            raise ValueError(f"匹配的运行态菜单有 {len(paths)} 条，请用 --app、--parent 或 --name 定位")
        menu = paths[0]
        status = run_browser(plan, "open", menu, task_space=space)
        if status == 0:
            print("已从首页打开 " + " → ".join([plan["app"]["name"], *menu["path"]]))
        return status
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("form", help="表单标识，--lookup 模式为完整中文菜单名")
    parser.add_argument("--app", help="挂载应用编码，默认取表单所属应用")
    parser.add_argument("--parent", help="应用下的父菜单路径，用 / 分隔。空值表示应用根目录")
    parser.add_argument("--name", help="菜单名称，默认使用表单中文名")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lookup", action="store_true", help="按完整中文名查询运行菜单，可用 --app、--parent 限定，唯一时可 --open")
    mode.add_argument("--preview", action="store_true", help="打开并填写开发平台新增菜单，保留待确认窗口")
    mode.add_argument("--mount", action="store_true", help="用开发平台保存，并回读设计态和运行态")
    mode.add_argument("--mount-sql", nargs=2, metavar=("MENU_ID", "LOCALE_ID"),
                      help="按授权写入所选环境元数据库后刷新平台缓存，传入预分配的菜单和中文行 ID")
    mode.add_argument("--remove-sql", metavar="MENU_ID", help="移除精确匹配的叶菜单并刷新平台缓存")
    mode.add_argument("--refresh", action="store_true", help="只向所选环境的开发平台请求应用元数据和菜单缓存刷新")
    parser.add_argument("--caption", help="SQL 挂载时使用的页面标题")
    parser.add_argument("--description", help="SQL 挂载时使用的菜单描述")
    parser.add_argument("--permission", help="SQL 挂载时使用的已核实权限项 ID")
    parser.add_argument("--entry-params", default="{}", help="SQL 挂载时使用的入口参数 JSON 对象")
    parser.add_argument("--hidden", action="store_true", help="SQL 挂载时仅保存不可见的设计态菜单")
    parser.add_argument("--open", action="store_true", help="从当前环境首页打开唯一匹配的运行态菜单")
    parser.add_argument("--env", choices=("dev", "prod"), default="dev", help="读取项目的对应环境配置，默认 dev")
    parser.add_argument("--task-space", type=int, help="复用当前代理控制的 ego-browser 任务空间，保留预填页或打开的业务页")
    args = parser.parse_args()
    if args.task_space is not None and (args.task_space <= 0 or not any((
            args.preview, args.mount, args.open, args.refresh, args.mount_sql, args.remove_sql))):
        parser.error("--task-space 须为正整数，只能与需要浏览器的操作一起使用")
    environment.select(args.env)
    if args.lookup and (args.name is not None or not args.form.strip()):
        parser.error("--lookup 需要非空菜单名，不与 --name 组合")
    if args.preview and args.open:
        parser.error("--preview 需要保留待确认窗口，不能组合 --open")
    if (args.preview or args.mount) and args.parent is None:
        parser.error("--preview 和 --mount 需要 --parent，应用根目录请传 --parent ''")
    if args.name and args.parent is None:
        parser.error("--name 需要与 --parent 一起使用")
    if args.remove_sql and (not args.app or args.parent is None or not args.name or args.open):
        parser.error("--remove-sql 需要 --app、--parent、--name，且不能组合 --open")
    if args.refresh and args.open:
        parser.error("--refresh 不能组合 --open")
    menu_id = args.mount_sql[0] if args.mount_sql else args.remove_sql
    if menu_id is not None and (not re.fullmatch(r"[1-9][0-9]{0,18}", menu_id) or int(menu_id) > 2**63 - 1):
        parser.error("菜单 ID 须为平台分配的正 long")
    if args.mount_sql:
        if not args.app or args.parent is None or (args.hidden and args.open):
            parser.error("--mount-sql 需要 --app 和 --parent，隐藏菜单不能组合 --open")
        _, locale_id = args.mount_sql
        if not re.fullmatch(r"[0-9A-Z+/=]{12}", locale_id):
            parser.error("中文行 ID 须为平台分配的 Base39 编码")
        try:
            args.entry_params = json.loads(args.entry_params)
        except json.JSONDecodeError:
            parser.error("入口参数须为有效 JSON 对象")
        if not isinstance(args.entry_params, dict):
            parser.error("入口参数须为 JSON 对象")
    elif args.caption or args.description or args.permission or args.hidden or args.entry_params != "{}":
        parser.error("页面标题、描述、权限项、入口参数与隐藏选项用于 --mount-sql")
    try:
        environment.require_project_config()
        with database_errors(), closing(connect_database()) as conn:
            if args.lookup:
                return lookup_menu(conn, args)
            plan = read_plan(conn, args)
            return execute(conn, args, plan)
    except (ImportError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    from cli_dependencies import enable_cli_dependencies
    enable_cli_dependencies()
    sys.exit(main())
