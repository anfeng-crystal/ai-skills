"""Bind a published native application home through the application editor."""
from database import cursor
from dts_transport import objects
from portal_menus import pick_form
from portal_ops import app_data, emit, ensure_owner, read_app, require, submit_and_readback, unique, values


HOME_TEMPLATES = {"/8T+06O/GOEH", "ccd20bac000001ac"}


def read_home_form(code, app):
    with cursor() as query:
        query.execute("""
            SELECT f.fid AS id, f.fnumber AS code, l.fname AS name, f.finheritpath AS ancestors,
                   f.fmodeltype AS model, f.fenabled AS enabled, u.fbizunitid AS unit,
                   EXISTS (SELECT 1 FROM public.t_meta_form r
                           WHERE r.ftype=1 AND r.fnumber=f.fnumber AND r.fkey=f.fnumber) AS published
            FROM public.t_meta_formdesign f
            JOIN public.t_meta_bizunitrelform u ON u.fformid=f.fid AND u.fbizappid=f.fbizappid
            LEFT JOIN public.t_meta_formdesign_l l ON l.fid=f.fid AND l.flocaleid='zh_CN'
            WHERE f.fnumber=%s AND f.fbizappid=%s LIMIT 2
        """, (code, app["id"]))
        form = dict(unique(query.fetchall(), "应用首页表单及功能分组"))
    require(form["model"] == "DynamicFormModel" and form["enabled"] == "1" and form["published"]
            and form["name"] and form["unit"] in {g["id"] for g in app["groups"]}
            and HOME_TEMPLATES.intersection((form["ancestors"] or "").split(",")),
            "首页须为本应用分组内、已启用发布并继承原生应用首页模板的动态表单")
    return form


def has_callback(reply, name):
    found = []
    for action in objects(reply):
        if action.get("a") != "addClientCallBack":
            continue
        payload = action.get("p")
        if isinstance(payload, list):
            for value in payload:
                if value == name or isinstance(value, dict) and value.get("name") == name:
                    found.append(value)
        elif payload == name or isinstance(payload, dict) and payload.get("name") == name:
            found.append(payload)
    require(len(found) <= 1, "原生应用保存回调重复")
    return bool(found)


def finish_home_callbacks(portal, page, result):
    for name in ("saveapphome", "configapphome"):
        if has_callback(result, name):
            result = portal.action(page, "", "clientCallBack", [name])
    return result


def configure_home(portal, args, app):
    ensure_owner(portal, app)
    require((app["id"], app["version"]) == (args.id, args.revision), "应用内码或版本在首页配置前变化")
    require(app["home_type"] == "0" and app["runtime_id"], "仅配置已有原生首页类型的业务应用")
    current = app["runtime_home_form"] or ""
    current_id = app["runtime_home_id"] or ""
    require(current_id == (app["home_id"] or "") == (app["design_home_id"] or "")
            and bool(current_id) == bool(current), "应用首页设计态与运行态不一致，请先核对原保存回执")
    form = read_home_form(args.form, app) if args.form is not None else None
    if current == args.form and form and form["id"] == current_id:
        emit("portal-home-readback", application=app["code"], previous=current, target=current,
             passed=True, changed=False)
        return
    require((args.expected_home or "") == current and (not args.clear or current),
            "替换或清空前，须用 --expected-home 核对当前首页编码")
    page, state = portal.child(portal.app_list(), "modifyapp", app_data(app), "bos_devportal_app_layout")
    initial = values(state)
    require(initial.get("number") == app["code"] and initial.get("mainformtype") == "0"
            and initial.get("alluserapp") is False, "原生应用编辑器的对象、首页类型或可见范围不匹配")
    if form:
        pick_form(portal, page, app, form, control="mainformname")
    else:
        edited = values(portal.update(page, {"mainformname": ""}))
        require(edited.get("mainformname") == "", "原生首页编辑器未确认所选首页已清空")
    emit("portal-home-preview", application=app["code"], previous=current, target=args.form,
         form_id=form["id"] if form else None)
    if not args.apply:
        return
    require(read_app(args.app) == app and (form is None or read_home_form(args.form, app) == form),
            "应用或首页表单在配置提交前变化")
    home_id, home_name, runtime_form = (form["id"], form["name"], form["code"]) if form else ("", "", "")
    stable = ("id", "name", "cloud_id", "route", "visible", "status", "all_users",
              "user_type", "groups", "menu_count", "runtime_visible", "runtime_status", "runtime_all_users")

    def matches(actual):
        return bool(actual and all(actual[k] == app[k] for k in stable)
                    and (actual["home_id"] or "", actual["home_name"] or "",
                         actual["design_home_id"] or "", actual["runtime_home_id"] or "",
                         actual["runtime_home_form"] or "") == (home_id, home_name, home_id, home_id, runtime_form))

    submit_and_readback(lambda: finish_home_callbacks(portal, page, portal.click(page, "btnsave")),
                        lambda: read_app(args.app), step="portal-home-readback", expected=matches)
