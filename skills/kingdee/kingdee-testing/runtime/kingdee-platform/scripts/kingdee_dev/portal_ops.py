"""Business applications and function packets through developer-portal forms."""
from contextlib import contextmanager
from hashlib import sha256
import json
import re
from xml.etree import ElementTree

import environment
from database import cursor, route_database
from dts_transport import form_id, objects
from records_session import native_session


def emit(step, **data):
    print(json.dumps({"step": step, "env": environment.selected, **data}, ensure_ascii=False), flush=True)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(rows, label):
    rows = list(rows)
    require(len(rows) == 1, f"{label} 命中 {len(rows)} 项，要求唯一")
    return rows[0]


def values(result):
    return {obj["k"]: obj["v"] for obj in objects(result) if "k" in obj and "v" in obj and isinstance(obj["k"], str)}


def cloud_by_name(name):
    with cursor() as query:
        query.execute("""
            SELECT c.fid AS bizcloudid, c.fnumber AS bizcloudnumber, c.fisv AS isv
            FROM public.t_meta_bizcloud c JOIN public.t_meta_bizcloud_l l ON l.fid=c.fid
            WHERE l.flocaleid='zh_CN' AND l.fname=%s LIMIT 2
        """, (name,))
        return dict(unique(query.fetchall(), "业务云"))


def read_app(code):
    with cursor() as query:
        query.execute("""
            SELECT a.fid AS id, a.fnumber AS code, l.fname AS name, a.fbizcloudid AS cloud_id,
                   c.fname AS cloud, cloud.fnumber AS cloud_code, a.fisv AS isv, a.fdbroute AS route, a.fvisible AS visible,
                   a.fdeploystatus AS status, a.falluserapp AS all_users, a.fusertype AS user_type,
                   btrim(a.fmainformid) AS home_id, btrim(a.fmainformname) AS home_name,
                   btrim(a.fmainformtype) AS home_type,
                   a.fcreater AS creator, a.fdata, r.fid AS runtime_id, r.fvisible AS runtime_visible,
                   r.fdeploystatus AS runtime_status, r.falluserapp AS runtime_all_users,
                   btrim(r.fhomeid) AS runtime_home_id, btrim(r.fhomenum) AS runtime_home_form
            FROM public.t_meta_bizapp a
            LEFT JOIN public.t_meta_bizapp_l l ON l.fid=a.fid AND l.flocaleid='zh_CN'
            LEFT JOIN public.t_meta_bizcloud_l c ON c.fid=a.fbizcloudid AND c.flocaleid='zh_CN'
            LEFT JOIN public.t_meta_bizcloud cloud ON cloud.fid=a.fbizcloudid
            LEFT JOIN public.t_meta_appruntime r ON r.fappid=a.fnumber
            WHERE lower(a.fnumber)=lower(%s) LIMIT 2
        """, (code,))
        rows = query.fetchall()
    if not rows:
        return None
    row = dict(unique(rows, "业务应用及其运行态"))
    require(row["code"] == code, "同名应用编码大小写不匹配")
    xml = row.pop("fdata")
    row["version"] = sha256(xml.encode()).hexdigest()
    root = ElementTree.fromstring(xml)
    row["design_home_id"] = root.findtext("./AppElement/*/MainFormID", "") or root.findtext("./AppElement/MainFormID", "")
    if row["home_id"] and row["runtime_home_form"] and row["home_id"] == row["design_home_id"] == row["runtime_home_id"]:
        row["home_state"] = "configured"
    elif not any(row[k] for k in ("home_id", "design_home_id", "runtime_home_id", "runtime_home_form")):
        row["home_state"] = "unconfigured"
    else:
        row["home_state"] = "mismatch"
    row["groups"] = [{"name": node.findtext("Name"), "id": node.findtext("Id"), "code": node.findtext("Number"),
                      "parent": node.findtext("ParentId")}
                     for node in root.findall("./AppFunctionPackets/*")]
    row["menu_count"] = len(root.findall("./AppMenus/*"))
    row["business_menu_count"] = sum(1 for node in root.findall("./AppMenus/*")
                                     if node.findtext("FormNumber") != "bas_appstarted"
                                     or node.findtext("Visible") not in ("0", "false")
                                     or node.findtext("ParentId") != row["id"])
    return row


def summary(app):
    return {key: value for key, value in app.items() if key != "creator"} if app else None


def app_data(app):
    return {"bizappid": app["id"], "bizcloudid": app["cloud_id"], "bizappnumber": app["code"],
            "bizappname": app["name"], "isv": app["isv"]}


class Portal:
    def __init__(self, client):
        self.client = client
        self.pages = []

    def action(self, page, key, method, args=None, post=None, *, app_id="bos"):
        result = self.client.action(page, key, method, args, post, app_id=app_id)
        failures = {"showErrorNotification", "showFormValidMsg"}
        require(not any(obj.get("a") in failures for obj in objects(result) if isinstance(obj.get("a"), str)),
                f"原生动作 {key}/{method} 被拒绝，请查原操作结果和平台日志")
        return result

    def load(self, page):
        return self.action(page, "", "loadData")

    def child(self, parent, command, data, form):
        opened = self.action(parent, "bizcustomlistap", "itemClick", [data, command])
        return self.child_form(opened, form)

    def child_form(self, opened, form):
        page = form_id(opened, form)
        self.pages.append((page, "bos"))
        return page, self.load(page)

    def app_list(self):
        root = self.client.open({"formId": "pc_devportal_main"}, expect_app="bos")
        self.pages.append((root["pageId"], "bos"))
        page, _ = self.child_form(self.load(root["pageId"]), "bos_devportal_bizapplist")
        return page

    def update(self, page, fields):
        edits = [{"k": key, "v": value, "r": -1} for key, value in fields.items()]
        return self.action(page, "", "updateValue", [], [{}, edits])

    def click(self, page, button, post=None):
        return self.action(page, button, "click", [], post or [{}, []])

    def close(self):
        for page, app_id in reversed(self.pages):
            try:
                result = self.action(page, "", "close", app_id=app_id)
                flags = [x for x in objects(result) if x.get("id") == "continue_close"
                         and re.sub(r"[\r\n]", "", str(x.get("msg", ""))) ==
                         "检测到您有更改内容，是否不保存直接退出？若不保存，将丢失这些更改。"]
                if len(flags) == 1:
                    self.action(page, "", "afterConfirm", ["continue_close", 6, flags[0].get("callbackValue") or ""],
                                app_id=app_id)
            except (ValueError, OSError):
                # A committed action may already have closed the page. Discard errors here, never replay it.
                continue


@contextmanager
def session(timeout):
    with native_session(timeout, reuse_only=True) as client:
        portal = Portal(client)
        try:
            yield portal
        finally:
            portal.close()


def ensure_owner(portal, app):
    require(app["all_users"] == "0" and app["runtime_all_users"] in (None, "0"), "仅支持非全员应用")
    require(str(app["creator"]) == str(portal.client.user_id), "当前身份不是应用创建人，拒绝变更")


def confirmation_text(result):
    return unique((x["text"] for x in objects(result) if x.get("k") == "message" and x.get("text")), "确认文案")


def confirm_prompt(result, callback, message):
    return unique((x for x in objects(result) if x.get("id") == callback and x.get("msg") == message),
                  "原生确认回调")


def submit_and_readback(submit, readback, *, step, expected):
    acknowledged = True
    try:
        submit()
    except (ValueError, OSError):
        acknowledged = False
    actual = readback()
    passed = expected(actual)
    emit(step, passed=passed, response_received=acknowledged, application=summary(actual))
    require(passed, "写入结果未确认，请回读原目标和操作记录后再决定是否重试")


def create_app(portal, args):
    from dts_transport import objects
    require(read_app(args.app) is None, "应用编码已存在")
    route_database(args.route)
    cloud = cloud_by_name(args.cloud)
    with cursor() as query:
        query.execute("""SELECT 1 FROM public.t_meta_bizapp_l l JOIN public.t_meta_bizapp a ON a.fid=l.fid
                         WHERE a.fbizcloudid=%s AND l.flocaleid='zh_CN' AND l.fname=%s LIMIT 1""",
                      (cloud["bizcloudid"], args.name))
        require(not query.fetchone(), "指定云内存在同名应用")
    page, state = portal.child(portal.app_list(), "addnewapp", cloud, "bos_devportal_app_layout")
    initial = values(state)
    require(initial.get("alluserapp") is False and initial.get("deploystatus") == "1"
            and initial.get("bizcloud", [])[:2] == [cloud["bizcloudnumber"], args.cloud]
            and initial.get("number") == "", "应用编辑器的云、状态或可见范围不匹配")
    require(any(x.get("k") == "db" and any(v[0] == args.route for v in x.get("st", []))
                for x in objects(state)), "该分库不在应用可选范围")
    fields = {"number": args.app, "name": {"zh_CN": args.name}, "visible": False}
    if initial.get("dbroute") != args.route:
        fields["db"] = args.route
    changed = values(portal.update(page, fields))
    edited = {**initial, **changed}
    require(all(edited.get(k) == v for k, v in fields.items()) and edited.get("dbroute") == args.route
            and edited.get("alluserapp") is False, "应用预填未回显目标值，已停止保存")
    emit("portal-create-preview", app=args.app, cloud=args.cloud, name=args.name, route=args.route,
         status="1", allUsers=False, visible=False, count=1)
    if not args.apply:
        return
    require(read_app(args.app) is None and cloud == cloud_by_name(args.cloud), "应用或云在预检后发生变化")
    from portal_home import finish_home_callbacks, has_callback

    native_home = False
    acknowledged = True
    try:
        result = portal.click(page, "btnsave")
        native_home = has_callback(result, "saveapphome") or has_callback(result, "configapphome")
        finish_home_callbacks(portal, page, result)
    except (ValueError, OSError):
        acknowledged = False
    saved = read_app(args.app)
    home_state = saved["home_state"] if saved else "unknown"
    next_action = "publish_native_home_then_portal_home" if home_state == "unconfigured" else None
    emit("portal-create-readback", application=summary(saved), response_received=acknowledged,
         home_state=home_state, next_action=next_action)
    require(saved and saved["name"] == args.name and saved["cloud_id"] == cloud["bizcloudid"]
            and saved["route"] == args.route and saved["status"] == "1" and saved["visible"] == "0",
            "应用创建结果不匹配，请按应用编码核对")
    ensure_owner(portal, saved)
    require(home_state == "configured" or acknowledged and not native_home and home_state == "unconfigured",
            "应用已创建，原生首页配置仍待回读核对")


def group_create(portal, args, app):
    ensure_owner(portal, app)
    require(not any(group["name"] == args.group or group["code"] == args.group_code for group in app["groups"]),
            "功能分组名称或编码已存在")
    pages, _ = portal.child(portal.app_list(), "changeTab_app", app_data(app), "bos_devportal_bizpagelist")
    page, state = portal.child(pages, "addnewunit", {**app_data(app), "bizunitid": "", "selectedunitid": ""},
                               "bos_devp_metadataunit")
    initial = values(state)
    require((initial.get("bizapp") or [])[:2] == [app["code"], app["name"]] and not initial.get("parentunitid"), "功能分组未回显目标应用")
    fields = {"name": {"zh_CN": args.group}, "number": args.group_code}
    edited = values(portal.update(page, fields))
    require(all(edited.get(k) == v for k, v in fields.items()), "功能分组未回显目标名称和编码")
    emit("portal-group-preview", app=args.app, group=args.group, code=args.group_code, count=1)
    if not args.apply:
        return
    require(read_app(args.app) == app, "应用在预检后发生变化")
    portal.click(page, "btnsave")
    saved = read_app(args.app)
    emit("portal-group-readback", application=summary(saved))
    require(saved and saved["id"] == app["id"] and len(saved["groups"]) == len(app["groups"]) + 1
            and all(g in saved["groups"] for g in app["groups"]), "功能分组保存结果不匹配")
    unique((g for g in saved["groups"] if g["name"] == args.group and g["code"] == args.group_code), "功能分组")


def group_is_empty(identifier):
    with cursor() as query:
        query.execute("""
            SELECT EXISTS(SELECT 1 FROM public.t_meta_bizunitrelform WHERE fbizunitid=%s
                          UNION ALL SELECT 1 FROM public.t_meta_pluginscript WHERE fbizunitid=%s
                          UNION ALL SELECT 1 FROM public.t_meta_bizunit WHERE fparentid=%s
                          UNION ALL SELECT 1 FROM public.t_meta_locking WHERE funitid=%s) AS occupied
        """, (identifier,) * 4)
        return not query.fetchone()["occupied"]


def group_delete(portal, args, app):
    ensure_owner(portal, app)
    require(app["id"] == args.id and app["version"] == args.revision, "应用内码或设计版本已变化")
    group = unique((g for g in app["groups"] if g["name"] == args.group and g["code"] == args.group_code
                    and g["id"] == args.group_id), "待删除功能分组")
    require(group["code"].lower() != "mainpage" and not any(g["parent"] == group["id"] for g in app["groups"])
            and group_is_empty(group["id"]), "默认首页、含子分组、表单、脚本或锁的分组不能删除")
    pages, _ = portal.child(portal.app_list(), "changeTab_app", app_data(app), "bos_devportal_bizpagelist")
    data = {**app_data(app), "bizunitid": group["id"], "bizunitname": group["name"]}
    result = portal.action(pages, "bizcustomlistap", "itemClick", [data, "deleteunit"])
    prompt = confirm_prompt(result, "unitDeleteCallBack", f'确定删除{group["name"]}吗？')
    emit("portal-group-delete-preview", app=args.app, group=group)
    if not args.apply:
        return
    require(read_app(args.app) == app and group_is_empty(group["id"]), "应用或分组依赖已变化")
    expected_groups = [g for g in app["groups"] if g != group]

    def matches(actual):
        with cursor() as query:
            query.execute("SELECT 1 FROM public.t_meta_bizunit WHERE fid=%s LIMIT 1", (group["id"],))
            residual = query.fetchone()
        return bool(actual and actual["id"] == app["id"] and actual["groups"] == expected_groups
                    and not residual and group_is_empty(group["id"]))

    submit_and_readback(lambda: portal.action(pages, "", "afterConfirm",
                                               [prompt["id"], 6, prompt.get("callbackValue") or ""], [{}, []]),
                        lambda: read_app(args.app), step="portal-group-delete-readback", expected=matches)


def change_application(portal, args, app):
    ensure_owner(portal, app)
    require(app["id"] == args.id and app["version"] == args.revision, "应用内码或设计版本已变化")
    require(app["status"] == app["runtime_status"] and app["visible"] == app["runtime_visible"],
            "应用设计态与运行态不同步")
    if args.mode == "visibility":
        target_status = app["status"]
        target_visible = args.visible
        require(target_visible == "1" or target_status == "1", "隐藏应用前先禁用")
    else:
        require(app["visible"] == "1", "启停前应用须可见")
        target_status = "2" if args.mode == "enable" else "1"
        target_visible = app["visible"]
    emit(f"portal-{args.mode}-preview", application=summary(app), status=target_status, visible=target_visible)
    if (app["status"], app["visible"]) == (target_status, target_visible):
        return
    if args.mode == "visibility":
        page, state = portal.child(portal.app_list(), "modifyapp", app_data(app), "bos_devportal_app_layout")
        initial = values(state)
        require(initial.get("number") == app["code"] and initial.get("alluserapp") is False
                and initial.get("visible") is (app["visible"] == "1")
                and initial.get("deploystatus") == app["status"], "编辑器应用、可见范围或状态与回读不一致")
        edited = values(portal.update(page, {"visible": target_visible == "1"}))
        require(edited.get("visible") is (target_visible == "1") and edited.get("alluserapp", False) is False,
                "编辑器未回显目标可见状态或改变全员范围")
        button = "btnsave"
    else:
        page, state = portal.child(portal.app_list(), "uploadapp", app_data(app), "bos_devportal_uploadapp")
        name = app["name"]
        prompt = f"是否确认启用“{name}”？" if args.mode == "enable" else f"确认要禁用“{name}”吗？"
        require(confirmation_text(state) == prompt, "启停确认文案不匹配")
        button = "btnok"
    if not args.apply:
        return
    require(read_app(args.app) == app, "应用在预检后发生变化")
    stable_fields = ("id", "name", "cloud_id", "route", "creator", "all_users", "runtime_all_users", "groups",
                     "menu_count", "user_type")

    def matches(actual):
        return bool(actual and all(actual[k] == app[k] for k in stable_fields)
                    and actual["status"] == actual["runtime_status"] == target_status
                    and actual["visible"] == actual["runtime_visible"] == target_visible)

    submit_and_readback(lambda: portal.click(page, button), lambda: read_app(args.app),
                        step=f"portal-{args.mode}-readback", expected=matches)


def direct_dependencies(app):
    # These are bounded existence checks. An application containing a business resource
    # must first be dismantled using its reviewed metadata and storage mapping.
    checks = {
        "表单": ("t_meta_formdesign", "fbizappid", app["id"]),
        "实体": ("t_meta_entitydesign", "fbizappid", app["id"]),
        "脚本": ("t_meta_pluginscript", "fbizappid", app["id"]),
        "动态插件": ("t_meta_dynplugin", "fbizappid", app["id"]),
        "扩展用例": ("t_meta_bizextcase", "fbizappid", app["id"]),
        "引用包": ("t_meta_apprefjar", "fbizappid", app["id"]),
        "功能分组的表单关联": ("t_meta_bizunitrelform", "fbizappid", app["id"]),
        "存储映射": ("t_meta_mainentityinfo", "fbizappid", app["id"]),
        "运行菜单": ("t_meta_menuruntime", "fappid", app["code"]),
        "锁": ("t_meta_locking", "fbizappnumber", app["code"]),
        "版本库配置": ("t_meta_svnmanage", "fbizappid", app["id"]),
    }
    found = []
    with cursor() as query:
        for label, (table, field, identifier) in checks.items():
            query.execute(f"SELECT 1 FROM public.{table} WHERE {field}=%s LIMIT 1", (identifier,))
            if query.fetchone():
                found.append(label)
        query.execute("SELECT 1 FROM public.t_meta_mainentityinfo WHERE fappid=%s LIMIT 1", (app["code"],))
        if query.fetchone() and "存储映射" not in found:
            found.append("存储映射")
    return found


def delete_application(portal, args, app):
    ensure_owner(portal, app)
    require(app["id"] == args.id and app["version"] == args.revision, "应用内码或设计版本已变化")
    require(app["status"] == app["runtime_status"] == "1", "删除前应用须已禁用")
    dependencies = direct_dependencies(app)
    emit("portal-delete-preview", application=summary(app), dependencies=dependencies)
    require(not dependencies, "存在业务资源、存储映射、锁或版本库配置，须先按依赖清理")
    require(app["business_menu_count"] == 0 and app["menu_count"] <= 1, "存在设计菜单，请先按菜单入口清理")
    page, state = portal.child(portal.app_list(), "deleteapp", {**app_data(app), "name": app["name"]},
                               "bos_devp_delbizapp")
    require(confirmation_text(state) == f'确定删除应用“{app["name"]}”的全部内容吗？'
            and values(state).get("delsvn") is False, "删除窗口未确认精确应用和保留 SVN")
    if not args.apply:
        return
    require(read_app(args.app) == app and not direct_dependencies(app), "应用或依赖在预检后发生变化")
    response_received = True
    result = []
    try:
        result = portal.click(page, "btnok")
    except (ValueError, OSError):
        response_received = False
    actual = read_app(args.app)
    with cursor() as query:
        query.execute("""
            SELECT EXISTS(SELECT 1 FROM public.t_meta_appruntime WHERE fappid=%s) AS runtime,
                   EXISTS(SELECT 1 FROM public.t_meta_bizunit WHERE fbizappid=%s) AS groups
        """, (app["code"], app["id"]))
        remaining = dict(query.fetchone())
    remaining["dependencies"] = direct_dependencies(app)
    passed = actual is None and not any(remaining.values())
    emit("portal-delete-readback", passed=passed, response_received=response_received, remaining=remaining,
         details_available=any(x.get("formId") == "bos_devp_deleteappmsg" for x in objects(result)),
         application=summary(actual))
    require(passed, "删除仍有残留或未确认，请核对原任务的应用删除结果与清单")


def run_portal(args):
    if args.mode == "create":
        with session(args.timeout) as portal:
            create_app(portal, args)
        return 0
    app = read_app(args.app)
    if args.mode == "show":
        emit("portal-show", app=args.app, application=summary(app))
        return 0
    require(app, "指定应用不存在")
    require(app["cloud"] == args.cloud, "应用所属云不匹配")
    if args.mode == "group-show":
        group = unique((g for g in app["groups"] if g["name"] == args.group), "功能分组")
        emit("portal-group-show", app=app["code"], appId=app["id"], group=group)
        return 0
    with session(args.timeout) as portal:
        if args.mode == "group-create":
            group_create(portal, args, app)
        elif args.mode == "group-delete":
            group_delete(portal, args, app)
        elif args.mode == "home":
            from portal_home import configure_home
            configure_home(portal, args, app)
        elif args.mode in ("visibility", "enable", "disable"):
            change_application(portal, args, app)
        elif args.mode == "delete":
            delete_application(portal, args, app)
        else:
            raise ValueError("不支持的应用操作")
    return 0


def add_portal_commands(commands):
    root = commands.add_parser("portal", help="原生业务应用、功能分组管理")
    modes = root.add_subparsers(dest="mode", required=True)
    for mode in ("show", "create", "group-create", "group-show", "group-delete", "visibility", "enable", "disable",
                 "home", "delete"):
        command = modes.add_parser(mode)
        command.add_argument("--app", required=True, help="业务应用编码")
        if mode != "show":
            command.add_argument("--cloud", required=True, help="业务云中文名")
        if mode == "create":
            command.add_argument("--name", required=True)
            command.add_argument("--route", required=True, help="已映射的应用分库")
        if mode.startswith("group-"):
            command.add_argument("--group", required=True, help="功能分组名称")
        if mode in ("group-create", "group-delete"):
            command.add_argument("--group-code", required=True)
        if mode == "group-delete":
            command.add_argument("--group-id", required=True)
        if mode in ("visibility", "enable", "disable", "delete", "group-delete", "home"):
            command.add_argument("--id", required=True, help="回读的应用内码")
            command.add_argument("--revision", required=True, help="回读的应用设计摘要")
        if mode == "visibility":
            command.add_argument("--visible", required=True, choices=("0", "1"))
        if mode == "home":
            target = command.add_mutually_exclusive_group(required=True)
            target.add_argument("--form", help="目标应用下已发布的原生首页表单编码")
            target.add_argument("--clear", action="store_true", help="恢复到未配置首页，须指定已核对的当前首页")
            command.add_argument("--expected-home", help="替换或清空前核对当前实际首页编码")
        if mode not in ("show", "group-show"):
            command.add_argument("--apply", action="store_true", help="确认提交，默认仅预填")
        command.add_argument("--timeout", type=int, default=60)
        command.set_defaults(verify_timeout=0, handler=run_portal)
