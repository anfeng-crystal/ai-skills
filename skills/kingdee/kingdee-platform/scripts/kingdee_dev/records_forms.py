"""Native list, editor, entry-grid and F7 callbacks for record operations."""
from contextlib import contextmanager
from decimal import Decimal
import re

from dts_transport import objects, form_id
from records_data import EDITABLE_REFERENCES, reference_entity


def single(items, message):
    found = list(items)
    if len(found) != 1:
        raise ValueError(message)
    return found[0]


def field_value(result, key):
    values = [x["v"] for x in objects(result) if x.get("k") == key and "v" in x]
    return values[-1] if values else None


def validate_reply(result, *, allow_confirm=False):
    if any(obj.get("id") == "billController_lockedConfirm" for obj in objects(result)):
        raise ValueError("目标记录存在编辑锁，未强制解锁。请核对状态，待原页面正常关闭后回读")
    for obj in objects(result):
        if obj.get("a") == "showConfirm" and not allow_confirm:
            raise ValueError("平台返回未授权的确认窗口，未代为确认")
        if obj.get("a") == "showFormValidMsg":
            fields = [p["f"] for p in objects(obj) if isinstance(p.get("f"), str)
                      and re.fullmatch(r"[a-zA-Z0-9_.]+", p["f"])]
            raise ValueError("表单校验失败，请检查字段 " + "、".join(dict.fromkeys(fields)))
        if obj.get("type") in (1, 2) and isinstance(obj.get("content"), str):
            raise ValueError("平台返回业务错误或警告，请核对表单规则及当前状态")
    return result


def list_grid(result, entity, number):
    return single((x for x in objects(result) if isinstance(x.get("dataindex"), dict)
                   and {entity + "_id", number} <= x["dataindex"].keys() and isinstance(x.get("rows"), list)),
                  f"平台未回显 {entity} 的唯一内码和编码列")


def matching_row(grid, entity, number, record):
    cols = grid["dataindex"]
    rows = [r for r in grid["rows"] if r[cols[number]] == record["number"]]
    row = single(rows, "列表或选择器中目标编码没有唯一匹配")
    if str(row[cols[entity + "_id"]]) != record["id"]:
        raise ValueError("列表或选择器的持久主键与输入不符")
    return row


def selection(row, cols, record, *, picker=False, post_columns=None):
    # 选中行的回传顺序由列表定义。例如单据和基础资料的组织、状态所在列不同。
    if post_columns:
        try:
            values = [row[cols[key]] for key in post_columns]
        except (IndexError, KeyError, TypeError) as error:
            raise ValueError("列表回传列与当前行不一致，未选择记录") from error
    else:
        # 未声明回传列的旧列表和选择器沿用原格式。
        name = row[cols["name"]] if "name" in cols else None
        values = [record["id"], record["number"], name, None]
        if picker:
            values.append(None)
    return [{"billlistap": {"fieldKey": "0", "row": row[0], "selRows": [row[0]], "selDatas": [values],
                            "isClientNewRow": False, "clientNewRows": ""}}, []]


def delete_confirmation(reply):
    prompt = single((x for x in objects(reply) if x.get("id") and isinstance(x.get("msg"), str)),
                    "删除确认回调不唯一，已停止")
    if (not any(x.get("a") == "showConfirm" for x in objects(reply)) or prompt["id"] != "contentChange" or
            not re.fullmatch(r"删除选中的\s*1\s*张单据后将无法恢复，是否确认删除？", prompt["msg"])):
        raise ValueError("未确认平台只删除当前选中的一张单据")
    return [prompt["id"], 6, prompt.get("callbackValue") or ""]


def entry_selection(key, index, field="0"):
    return [{key: {"row": index, "selRows": [index], "selDatas": [], "fieldKey": field,
                   "isClientNewRow": False, "clientNewRows": "", "preSelRow": index}}, []]


def entry_grid(loaded, key):
    return single((x["data"] for x in objects(loaded) if x.get("k") == key and isinstance(x.get("data"), dict)
                   and isinstance(x["data"].get("rows"), list) and isinstance(x["data"].get("dataindex"), dict)),
                  f"平台未加载 {key} 的唯一分录数据")


def row_positions(grid, saved):
    rows, cols = grid["rows"], grid["dataindex"]
    if len(rows) != len(saved):
        raise ValueError("表单分录条数和持久记录不一致")
    positions = {}
    for actual, record in zip(rows, saved):
        if "id" not in cols or str(actual[cols["id"]]) != record["id"]:
            raise ValueError("未能通过持久内码定位分录，未按行号推测目标")
        positions[record["id"]] = actual[cols.get("rk", 0)]
    if len(set(positions.values())) != len(rows):
        raise ValueError("平台分录行索引不唯一")
    return positions


def available_entry_row(grid):
    rows, columns = grid["rows"], grid["dataindex"]
    if not rows:
        return None
    id_key = "id" if "id" in columns else "fentryid" if "fentryid" in columns else None
    if len(rows) != 1 or id_key is None or rows[0][columns[id_key]] not in ("0", 0, None, ""):
        raise ValueError("新单分录的默认行没有可确认的未持久内码")
    return rows[0][columns.get("rk", 0)]


class RecordForms:
    def __init__(self, session, model):
        self.session = session
        self.model = model
        self.app = model.routes["binding"]["app"]

    def act(self, page, control, method, args=None, post=None, *, app=None, allow_confirm=False):
        result = self.session.action(page, control, method, args, post, app_id=app or self.app)
        return validate_reply(result, allow_confirm=allow_confirm)

    def toolbar(self, page, view, operation, post=None):
        control, button = self.model.route(view, operation)
        return self.act(page, control, "itemClick", [button, operation], post or [{}, []],
                        allow_confirm=operation == "delete")

    @contextmanager
    def page(self, page_id, *, editor=False):
        # Only discard unsaved edits from this invocation's own temporary editor.
        try:
            yield page_id
        finally:
            try:
                self.session.close_page(page_id, self.app, discard=editor)
            except ValueError:
                # A save or deletion can have already closed the native page.
                pass

    def delete_detail(self, plan):
        # Use the registered detail action only when the caller selected it before any write.
        model, before = self.model, plan.before
        if plan.mode != "delete" or not before or model is not plan.model:
            raise ValueError("仅允许原对象已预检的单条删除")
        config = self.session.open({"formId": model.form, "pkId": before["id"]}, expect_app=self.app)
        with self.page(config["pageId"]) as page:
            data = self.act(page, "", "loadData")
            if (field_value(data, model.number) != before["number"] or
                    field_value(data, model.status) != before["status"]):
                raise ValueError("原生详情编码或状态与预检不符")
            current = model.read({model.number: before["number"]}, [])
            if not current or current["id"] != before["id"]:
                raise ValueError("详情编码没有唯一对应到原主键")
            plan.guard()
            reply = self.toolbar(page, "form", "delete")
            confirm = single((x for x in objects(reply) if x.get("a") == "showConfirm"),
                             "详情删除确认窗口不唯一，已停止")
            prompt = single((x for x in objects(confirm) if x.get("id") and isinstance(x.get("msg"), str)),
                            "详情删除确认回调不唯一，已停止")
            if prompt["msg"].replace("\r", "").replace("\n", "") != "删除该记录后将无法恢复，确定删除？":
                raise ValueError("未确认平台仅删除当前详情，已停止")
            plan.guard()
            self.act(page, "", "afterConfirm", [prompt["id"], 6, prompt.get("callbackValue") or ""], [{}, []])

    def execute(self, plan):
        if plan.mode == "update":
            config = self.session.open({"formId": self.model.form, "pkId": plan.before["id"]}, expect_app=self.app)
            with self.page(config["pageId"], editor=True) as page:
                loaded = self.act(page, "", "loadData")
                if field_value(loaded, self.model.number) != plan.before["number"]:
                    raise ValueError("原生详情回显的编码不匹配")
                edited = self.toolbar(page, "form", "modify")
                if not any(x.get("a") == "setFormStatus" for x in objects(edited)):
                    raise ValueError("未确认表单进入修改状态")
                self.save(page, loaded, plan)
            return
        params = {"formId": self.model.routes["binding"]["form"], "billFormId": self.model.form, "type": "list"}
        config = self.session.open(params, expect_app=self.app)
        with self.page(config["pageId"]) as page:
            grid = list_grid(self.act(page, "", "loadData"), self.model.form, self.model.number)
            if plan.mode == "new":
                opened = self.toolbar(page, "list", "new")
                with self.page(form_id(opened, self.model.form), editor=True) as editor:
                    loaded = self.act(editor, "", "loadData")
                    initial = field_value(loaded, self.model.number)
                    self.save(editor, loaded, plan)
                    # This is the opening value. Editing the form can change a conditional preview.
                    return initial if isinstance(initial, str) and initial.strip() else None
            else:
                self.change_status(page, grid, plan)

    def change_status(self, page, grid, plan):
        model, record = self.model, plan.before
        if not any(r[grid["dataindex"][model.number]] == record["number"] for r in grid["rows"]):
            result = self.act(page, "filtercontainerap", "commonSearch",
                              [[{"FieldName": [model.number], "Value": [record["number"]]}], [], model.form],
                              [{"filtercontainerap": {"triggerSearch": True}}, []])
            grid = list_grid(result, model.form, model.number)
        row = matching_row(grid, model.form, model.number, record)
        if model.status in grid["dataindex"] and row[grid["dataindex"][model.status]] != record["status"]:
            raise ValueError("列表状态与独立回读不一致")
        post = selection(row, grid["dataindex"], record, post_columns=grid.get("postcols"))
        self.act(page, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], post)
        plan.guard()
        reply = self.toolbar(page, "list", plan.mode, post)
        if plan.mode == "delete":
            args = delete_confirmation(reply)
            plan.guard()
            self.act(page, "", "afterConfirm", args, [{}, []])

    def save(self, page, loaded, plan):
        fields = dict(plan.row.get("fields", {}))
        if plan.mode == "new" and "number" in plan.row:
            if field_value(loaded, self.model.number):
                raise ValueError("平台已预填编码，未覆盖原生编号")
            fields = {self.model.number: plan.row["number"], **fields}
        self.fill(page, loaded, fields)
        for key, changes in plan.row.get("entries", {}).items():
            original = plan.before["entries"][key] if plan.before else []
            self.change_entries(page, entry_grid(loaded, key), key, original, changes, new=plan.mode == "new")
        plan.guard()
        self.toolbar(page, "form", "save")

    def change_entries(self, page, grid, key, original, changes, *, new=False):
        first = available_entry_row(grid) if new else None
        positions = {} if new else row_positions(grid, original)
        # Keep row keys stable while editing. Delete from the bottom before appending new rows.
        for change in changes:
            if "id" in change and not change.get("delete"):
                self.fill(page, [], change["fields"], key, positions[change["id"]])
        removed = sorted((positions[c["id"]] for c in changes if c.get("delete")), reverse=True)
        for index in removed:
            post = entry_selection(key, index)
            self.act(page, key, "entryRowClick", [index], post)
            self.toolbar(page, "form", "deleteentry", post)
        index = len(original) - len(removed)
        for change in changes:
            if "id" not in change:
                if first is None:
                    self.toolbar(page, "form", "newentry")
                    self.fill(page, [], change["fields"], key, index)
                else:
                    self.fill(page, [], change["fields"], key, first)
                    first = None
                index += 1

    def fill(self, page, loaded, fields, entry=None, row=-1):
        table = self.model.head if entry is None else self.model.entries[entry]
        for key, value in fields.items():
            prop = table.prop(key)
            post = entry_selection(entry, row, key) if entry else [{}, []]
            if prop["_Type_"] in EDITABLE_REFERENCES:
                if entry:
                    self.act(page, entry, "entryRowClick", [row], post)
                self.pick(page, key, reference_entity(prop), value, post, user=prop["_Type_"] == "UserProp",
                          bill=prop["_Type_"] == "RefBillProp")
                continue
            if prop["_Type_"] == "MuliLangTextProp":
                old = field_value(loaded, key)
                value = {**(old if isinstance(old, dict) else {}), "zh_CN": value}
            if isinstance(value, Decimal):
                value = format(value, "f")
            post[1].append({"k": key, "v": value, "r": row})
            self.act(page, "", "updateValue", [], post)

    def pick(self, page, key, entity, ref, post, *, user=False, bill=False):
        opened = self.act(page, key, "click", [], post)
        forms = {"bos_listf7", "bos_treelistf7", "bos_templatetreelistf7"}
        if user:
            forms = {"bos_usertreelistf7"}
        picker = single((x for x in objects(opened) if x.get("formId") in forms and x.get("pageId")),
                        f"{key} 未打开唯一的原生 F7 选择器")
        if picker.get("billFormId") and picker["billFormId"] != entity:
            raise ValueError("F7 引用对象与运行期登记不匹配")
        pid = picker["pageId"]
        app = picker.get("appId") or self.app
        closed = False
        try:
            self.act(pid, "", "loadData", app=app)
            number_key = "billno" if bill else "number"
            result = self.act(pid, "filtercontainerap", "commonSearch",
                              [[{"FieldName": [number_key] if user or bill else [number_key, "name"],
                                 "Value": [ref["number"]]}], [], entity],
                              [{"filtercontainerap": {"triggerSearch": True}}, []], app=app)
            grid = list_grid(result, entity, number_key)
            row = matching_row(grid, entity, number_key, ref)
            selected = selection(row, grid["dataindex"], ref, picker=True)
            cols = grid["dataindex"]
            if user and "status" in cols:
                selected[0]["billlistap"]["selDatas"][0][3] = row[cols["status"]]
            self.act(pid, "billlistap", "entryRowClick", [row[0]], selected, app=app)
            reply = self.act(pid, "btnok", "click", [], selected, app=app)
            closed = any(x.get("a") == "closeWindow" for x in objects(reply))
            echoed = field_value(reply, key)
            has_key = isinstance(echoed, list) and echoed and str(echoed[0]) in (ref["id"], ref["number"])
            has_user_name = user and "name" in cols and echoed == row[cols["name"]]
            if not (has_key or has_user_name):
                raise ValueError(f"F7 返回后未回显 {key} 目标记录")
        finally:
            if not closed:
                self.act(pid, "btncancel", "click", [], [{}, []], app=app)
