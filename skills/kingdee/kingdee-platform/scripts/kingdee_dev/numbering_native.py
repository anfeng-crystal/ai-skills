"""Cosmic's code-rule list, new-rule editor and scoped serial dialogs."""
import json
import re

from database import cursor
from operation_routes import read_operation_routes

RULE = "bos_coderule"
EDITOR = "bos_coderule_edit"
LIST = "bos_coderule_list"
PICKER = "bos_entityobject"
SERIALS = {"max": ("maxserial", "bos_coderule_maxserial", "maxserial", "btndelete"),
           "gap": ("intermitno", "bos_coderule_intermitno", "serial", "baritemap1")}


def single(values, label):
    values = list(values)
    if len(values) != 1:
        raise ValueError(f"原生{label}命中 {len(values)} 项，须唯一")
    return values[0]


def value(result, key):
    from dts_transport import objects
    return single((o["v"] for o in objects(result) if o.get("k") == key and "v" in o), key)


def grid(result, key):
    from dts_transport import objects
    return single((o for o in objects(result) if isinstance(o.get("dataindex"), dict)
                   and key in o["dataindex"] and isinstance(o.get("rows"), list)), key + " 列表")


def row_value(data, row, key):
    pos = data["dataindex"].get(key)
    if not isinstance(row, list) or type(pos) is not int or not 0 <= pos < len(row):
        raise ValueError(f"平台列表缺少可核对的 {key} 列")
    return row[pos]


def appended_card(result, columns):
    from dts_transport import objects

    args = single((o.get("args") for o in objects(result)
                   if o.get("key") == "entryentity" and o.get("methodname") == "appendRows"),
                  "编码分段增量")
    rows = single(args, "编码分段增量参数") if isinstance(args, list) else None
    if not isinstance(rows, list):
        raise ValueError("原生编码分段增量格式不明")
    row = single(rows, "新增编码分段")
    key = row_value(columns, row, "rk")
    if type(key) is not int or key < 0 or row_value(columns, row, "attributetype") != "1":
        raise ValueError("原生新增编码分段的行键或常量类型不匹配")
    return key


def selection(row, details, *, key="billlistap", field="0"):
    return [{key: {"fieldKey": field, "row": row, "selRows": [row], "selDatas": details,
                   "isClientNewRow": False, "clientNewRows": ""}}, []]


def deletion_confirmation(result, *, rule):
    from dts_transport import objects
    prompt = single((o for o in objects(result) if o.get("id") and isinstance(o.get("msg"), str)), "删除确认")
    message = re.sub(r"\s+", "", prompt["msg"])
    if rule:
        ok = prompt["id"] == "delete_confirm" and message == "删除选中的1条记录后将无法恢复确定要删除该记录吗？"
    elif message == "删除选中的1张单据后将无法恢复，是否确认删除？":
        ok = prompt["id"] == "contentChange"
    else:
        ok = re.fullmatch(r"删除选中的1张单据后将无法恢复[，。]?确定要删除该单据吗？", message)
    if not ok:
        raise ValueError("删除确认的对象、数量或提示不匹配，未确认")
    return [prompt["id"], 6, prompt.get("callbackValue") or ""]


class RuleList:
    def __init__(self, client):
        self.client = client
        with cursor() as query:
            query.execute("SELECT DISTINCT fparams FROM public.t_meta_menuruntime WHERE fformid=%s", (RULE,))
            params = single((json.loads(x["fparams"]) for x in query.fetchall()), "编码规则菜单")
        if params.get("formId") != LIST or params.get("billFormId") != RULE:
            raise ValueError("编码规则运行菜单指向了其他业务对象")
        self.routes = read_operation_routes({}, owners={RULE, EDITOR, *(s[1] for s in SERIALS.values())})
        root = client.open({"formId": LIST, "billFormId": RULE, "type": "list"}, expect_app="bos")
        self.page = root["pageId"]
        self.act(self.page, "", "loadData")

    def act(self, page, key, method, args=None, post=None, *, confirm=False):
        from dts_transport import objects
        res = self.client.action(page, key, method, args, post)
        invalid = ("showFormValidMsg", "showErrMsg", "showErrorNotification", "showTipNotification")
        if any(o.get("a") in invalid or (not confirm and o.get("a") == "showConfirm") for o in objects(res)):
            raise ValueError(f"编码规则 {key}/{method} 返回校验错误或意外确认，请先回读")
        return res

    def toolbar(self, page, owner, button, operation, post=None, *, confirm=False):
        view = "form" if owner == EDITOR else "list"
        route = self.routes[owner]
        if (route.get("binding", {}).get("app") != "bos" or
                route[view].get("toolbarap", {}).get(button) != [operation] or
                operation and not route["operations"].get(operation)):
            raise ValueError(f"原生编码操作路由不匹配 {owner}.{button}")
        return self.act(page, "toolbarap", "itemClick", [button, operation], post or [{}, []], confirm=confirm)

    def search(self, page, owner, key, text, filters=None):
        args = [[{"FieldName": [key], "Value": [text]}], filters or [], owner]
        res = self.act(page, "filtercontainerap", "commonSearch", args, [{"filtercontainerap": {"triggerSearch": True}}, []])
        return grid(res, owner + "_id")

    def new_editor(self, form):
        from dts_transport import objects, form_id
        opened = self.toolbar(self.page, RULE, "btn_add", "donothingnull")
        editor = form_id(opened, EDITOR)
        loaded = self.act(editor, "", "loadData")
        opened = self.act(editor, "bizobjectid", "click", [], [{}, []])
        picker = single((o["pageId"] for o in objects(opened) if o.get("formId") in ("bos_treelistf7", "bos_listf7")
                         and o.get("billFormId") == PICKER and o.get("pageId")), "业务对象选择器")
        self.act(picker, "", "loadData")
        data = self.search(picker, PICKER, "number", form)
        row = single((r for r in data["rows"] if row_value(data, r, "number") == form), "可选业务对象")
        if row_value(data, row, PICKER + "_id") != form:
            raise ValueError("业务对象选择器内码与技术编码不一致")
        post = selection(row[0], [[form, form, row_value(data, row, "name"), None, None]])
        self.act(picker, "billlistap", "entryRowClick", [row[0]], post)
        selected = self.act(picker, "btnok", "click", [], post)
        obj = value(selected, "bizobjectid")
        if not isinstance(obj, list) or not obj or obj[0] != form:
            raise ValueError("原生编辑器未回显选定的业务对象")
        return editor, selected, grid(loaded, "fixval")

    def prepare(self, form, spec, example):
        editor, selected, columns = self.new_editor(form)
        number = value(selected, "number")
        if not isinstance(number, str) or not number.strip():
            raise ValueError("未读到平台生成的规则编码")
        # F7 replaces the initial card and addcard appends one. Reloading resets the editor.
        first = appended_card(selected, columns)

        def update(values, row=-1):
            fields = [{"k": k, "v": v, "r": row} for k, v in values.items()]
            return self.act(editor, "", "updateValue", [], [{}, fields])

        separator = spec["separator"] or "[SPECIAL_EMPTY_VALUE]"
        update({"name": {"zh_CN": spec["name"]}, "splitsign": separator, "isaddview": True,
                "ismodifiable": spec["editable"], "isupdaterecover": spec["renumber"]})
        update({"fixval": spec["prefix"]}, first)
        added = self.act(editor, "addcard", "click", [], [{}, []])
        second = appended_card(added, columns)
        if second == first:
            raise ValueError("原生流水分段与常量分段行键重复")
        post = selection(second, [], key="entryentity", field="attributetype")
        self.act(editor, "entryentity", "entryRowClick", [second], post)
        update({"attributetype": "16"}, second)
        changed = update({"length": spec["digits"], "initial": spec["initial"], "step": spec["step"],
                          "isfillwithzero": True, "isautoincrlength": False, "splitsignentry": separator}, second)
        if value(changed, "example") != example:
            raise ValueError("原生示例与预期常量、分隔符和流水不一致，未提交")
        return number, lambda: self.toolbar(editor, EDITOR, "btn_save", "")

    def select_rule(self, rule):
        data = self.search(self.page, RULE, "name", rule["name"],
                           [{"FieldName": ["enable"], "Value": [rule["enabled"]]}])
        row = single((r for r in data["rows"] if row_value(data, r, RULE + "_id") == rule["id"]), "目标规则")
        name = row_value(data, row, "name")
        if (row_value(data, row, "enable") != rule["enabled"] or
                name != rule["name"] or row_value(data, row, "number") != rule["number"]):
            raise ValueError("编码规则列表与数据库的内码、编码、名称或状态不一致")
        self.post = selection(row[0], [[rule["id"], rule["number"], name, None]])
        self.act(self.page, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], self.post)

    def set_enabled(self, enabled):
        return self.toolbar(self.page, RULE, "btn_enable" if enabled else "btn_disable",
                            "donothing" if enabled else "disable", self.post)

    def serial_grid(self, kind):
        from dts_transport import form_id
        command, owner, field, _ = SERIALS[kind]
        page = form_id(self.toolbar(self.page, RULE, command, "", self.post), "bos_list")
        data = grid(self.act(page, "", "loadData"), owner + "_id")
        rows = {}
        for row in data["rows"]:
            identifier = row_value(data, row, owner + "_id")
            if not identifier or identifier in rows:
                raise ValueError("流水列表缺少唯一主键")
            rows[identifier] = (row[0], row_value(data, row, field))
        return page, rows

    def delete(self, recheck, serial=None):
        if serial is None:
            page = self.page
            action = (RULE, "btn_delete", "", self.post)
        else:
            kind, identifier = serial["kind"], serial["id"]
            _, owner, _, button = SERIALS[kind]
            page, rows = self.serial_grid(kind)
            if identifier not in rows:
                raise ValueError("目标流水未出现在本规则的原生列表中")
            row, displayed = rows[identifier]
            if kind == "gap" and str(displayed) != str(serial["value"]):
                raise ValueError("断号实际值与数据库不符")
            post = selection(row, [[identifier, None, None, None]])
            self.act(page, "billlistap", "entryRowClick", [row, "__selectByCheckBox__"], post)
            action = (owner, button, "delete", post)
        recheck()
        prompt = self.toolbar(page, *action, confirm=True)
        args = deletion_confirmation(prompt, rule=serial is None)
        recheck()
        return self.act(page, "", "afterConfirm", args, [{}, []])
