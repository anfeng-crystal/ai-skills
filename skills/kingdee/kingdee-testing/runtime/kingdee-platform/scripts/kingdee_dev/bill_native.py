"""Native bill wizard, export and printing over an existing verified session."""
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urljoin, urlsplit
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from database import site_origin
from dts_transport import objects
from operation_routes import IDENTIFIER, read_operation_routes
from records_forms import field_value, list_grid, matching_row, single, validate_reply
from records_session import native_session


MAX_FILE = 50 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOWNLOADS = {
    "xlsx": {"/ierp/form/export.do", "/ierp/attachment/download.do"},
    "pdf": {"/ierp/api/print/download.do"},
}


def invoke_bill_cli(mode, timeout, *, context, emit, path=None, digest=None, output=None, guard=None):
    import requests

    form = context["form"]
    routes = read_operation_routes(context, owners={form})[form]
    binding = routes.get("binding")
    if not binding or binding["entity"] != form:
        raise ValueError("目标单据没有唯一的运行期应用和列表绑定")
    try:
        with native_session(timeout) as session, ExitStack() as pages:
            transport = BillNative(session, pages, context, routes, emit)
            if mode == "preview":
                transport.preview(output)
            elif mode == "export":
                transport.export(output)
            elif mode in {"import", "session"}:
                transport.open_import(Path(path) if path is not None else None, digest, guard)
            else:
                raise ValueError("无效的单据传输动作")
    except requests.RequestException:
        raise ValueError("平台未确认单据文件请求，请核对本次原生动作及独立回读后再决定是否重试") from None


class BillNative:
    def __init__(self, session, pages, context, routes, emit):
        self.session, self.pages, self.context = session, pages, context
        self.routes, self.emit = routes, emit
        self.form = context["form"]
        self.app = routes["binding"]["app"]

    def keep_page(self, page, app):
        def close():
            try:
                self.session.action(page, "", "close", app_id=app)
            except ValueError:
                pass

        self.pages.callback(close)
        return page, app

    def child(self, result, form):
        matches = {(x["pageId"], x.get("appId") or "bos") for x in objects(result)
                   if x.get("formId") == form and isinstance(x.get("pageId"), str) and x["pageId"]}
        page, app = single(matches, f"平台未返回唯一的 {form} 页面")
        if not isinstance(app, str) or not IDENTIFIER.fullmatch(app):
            raise ValueError(f"平台返回的 {form} 应用路由无效")
        return self.keep_page(page, app)

    def act(self, page, control, method, args=None, post=None, *, allow_confirm=False):
        result = self.session.action(page[0], control, method, args, post, app_id=page[1])
        return validate_reply(result, allow_confirm=allow_confirm)

    def toolbar(self, page, view, button, operation, *, allow_confirm=False):
        required = "printpreview" if operation == "selecttplprint" else operation
        if self.routes["operations"].get(required) is not True:
            raise ValueError(f"目标单据没有启用原生操作 {required}")
        if operation == "exportlist_expt" and view == "list":
            # The platform generates this button for the registered export operation.
            control = "toolbarap"
        else:
            control = single((name for name, buttons in self.routes[view].items()
                              if required in buttons.get(button, [])),
                             f"目标单据没有唯一匹配的 {view} 工具栏操作 {button}/{required}")
        return self.act(page, control, "itemClick", [button, operation], [{}, []], allow_confirm=allow_confirm)

    def list_page(self):
        config = self.session.open({"formId": self.routes["binding"]["form"],
                                    "billFormId": self.form, "type": "list"}, expect_app=self.app)
        page = self.keep_page(config["pageId"], self.app)
        list_grid(self.act(page, "", "loadData"), self.form, self.context["numberField"])
        return page

    def open_import(self, path, digest, guard):
        page = self.list_page()
        wizard = self.child(self.toolbar(page, "list", "importdata", "importdata"), "bos_importstart")
        loaded = self.act(wizard, "", "loadData")
        name = self.context["name"]
        if not name or name not in json.dumps(loaded, ensure_ascii=False):
            raise ValueError("导入向导回显的业务对象不匹配")
        self.emit({"step": "bill-import-session", "form": self.form, "transport": "cli"})
        if path is None:
            return
        if self.context["importMode"] != "new":
            for field, value in (("importtype", self.context["importMode"]), ("keyfields", self.context["keyField"])):
                reply = self.act(wizard, "", "updateValue", [], [{}, [{"k": field, "v": value, "r": -1}]])
                if field_value(reply, field) not in (None, value):
                    raise ValueError(f"导入向导回显的 {field} 与预检不符")
        self.upload(wizard, path, digest)
        if guard is not None:
            guard()
        try:
            started = self.act(wizard, "btnok", "click", [], [{}, []])
            progress = self.child(started, "bos_importing")
            self.wait_import(progress)
        except ValueError as error:
            raise ValueError(f"单据导入结果未确认：{error}。请回读目标单据及本次任务，再决定是否重试") from None

    def upload(self, wizard, path, digest):
        with path.open("rb") as stream:
            content = stream.read(MAX_FILE + 1)
            modified = os.fstat(stream.fileno()).st_mtime_ns // 1_000_000
        if not digest or not content or len(content) > MAX_FILE or sha256(content).hexdigest() != digest:
            raise ValueError("工作簿在预检后发生变化或超出大小限制")
        file = {"uid": f"rc-upload-{uuid4()}", "name": path.name, "size": len(content), "lastModified": modified}
        self.act(wizard, "btnupload", "beforeUpload", [[file]], [{}, []])
        with self.session.session.post(
            self.session.base + "/attachment/upload.do?suffix=.xlsx",
            data={"url": path.name, "appId": self.context["app"], "fId": self.form, "pageId": wizard[0]},
            files={"file": (path.name, content, XLSX)},
            headers={"kd-csrf-token": self.session.csrf, "ajax": "true", "x-requested-with": "XMLHttpRequest"},
            timeout=self.session.timeout, allow_redirects=False,
        ) as response:
            if response.status_code != 200:
                raise ValueError(f"平台单据上传返回 HTTP {response.status_code}")
            staged = response.json()
        if (not isinstance(staged, dict) or not isinstance(staged.get("url"), str) or not staged["url"] or
                staged.get("status") in {"fail", "error"} or
                staged.get("size") is not None and str(staged["size"]) != str(len(content))):
            raise ValueError("文件服务未确认完整暂存")
        self.act(wizard, "btnupload", "upload", [[{**file, "url": staged["url"], "newFormat": True}]], [{}, []])
        self.emit({"step": "uploaded", "bytes": len(content), "transport": "cli"})

    def wait_import(self, progress):
        result = self.act(progress, "", "loadData")
        while True:
            text = json.dumps(result, ensure_ascii=False)
            if re.search(r"部分数据导入成功|全部数据导入失败|导入数据异常|本次没有导入", text):
                raise ValueError("原生导入报告有失败或跳过")
            if "全部数据导入成功" in text:
                count = re.search(r"全部数据导入成功，共(?:<[^>]+>|\\n|\s)*(\d+)", text)
                reported = int(count.group(1)) if count else None
                if reported is not None and reported != self.context["expectedCount"]:
                    raise ValueError("原生导入报告条数与工作簿预检不一致")
                self.emit({"step": "bill-import-completed", "reportedCount": reported, "transport": "cli"})
                return
            if any(x.get("percent") == 100 for x in objects(result)):
                if not self.context["allNew"]:
                    raise ValueError("平台只返回进度，更新或覆盖批次需要本次原生成功回执")
                self.emit({"step": "bill-task-finished", "percent": 100, "verification": "business-database"})
                return
            sleep(min(0.85, self.session.timeout))
            result = self.act(progress, "progressbarap", "getPercent")

    def export(self, output):
        page = self.list_page()
        field = self.context["numberField"]
        code = self.context["number"]
        search = self.act(page, "filtercontainerap", "commonSearch",
                          [[{"FieldName": [field], "Value": [code]}], self.context["filters"], self.form],
                          [{"filtercontainerap": {"triggerSearch": True}}, []])
        grid = list_grid(search, self.form, field)
        matching_row(grid, self.form, field, {"id": self.context["id"], "number": code})
        if len(grid["rows"]) != 1:
            raise ValueError("原生列表搜索结果超出指定单据范围")
        prompt = self.toolbar(page, "list", "exportlist_expt", "exportlist_expt", allow_confirm=True)
        confirmation = single((item for item in objects(prompt) if item.get("id") == "ExportListConfirmCallBack"
                               and isinstance(item.get("msg"), str)), "没有唯一的原生导出确认")
        if not re.search(r"导出\s*1\s*条", confirmation["msg"]):
            raise ValueError("平台确认的导出范围并非一张单据")
        response = self.act(page, "", "afterConfirm",
                            [confirmation["id"], 6, confirmation.get("callbackValue") or ""], [{}, []])
        progress = self.child(response, "bos_exportdataprogress")
        response = self.act(progress, "", "loadData")
        while True:
            urls = {item["p"][0] for item in objects(response) if item.get("a") == "download"
                    and isinstance(item.get("p"), list) and item["p"] and isinstance(item["p"][0], str)}
            if urls:
                url = single(urls, "平台未返回唯一的单据导出文件")
                self.download(url, "xlsx", output)
                return
            if any(item.get("a") == "closeWindow" for item in objects(response)):
                raise ValueError("导出进度窗口已结束，缺少已核实的文件动作")
            sleep(min(0.85, self.session.timeout))
            response = self.act(progress, "progressbarap", "getPercent")

    def preview(self, output):
        config = self.session.open({"formId": self.form, "pkId": self.context["id"]}, expect_app=self.app)
        page = self.keep_page(config["pageId"], self.app)
        data = self.act(page, "", "loadData")
        if field_value(data, self.context["numberField"]) != self.context["number"]:
            raise ValueError("打印表单回显的单据编码不匹配")
        template = self.context.get("printTemplate")
        if template:
            result = self.choose_template(page, template["id"])
        else:
            result = self.toolbar(page, "form", "bar_print", "printpreview")
        preview = self.child(result, "bos_printpreview")
        loaded = self.act(preview, "", "loadData")
        url = single({item["v"] for item in objects(loaded) if item.get("k") == "iframeap"
                      and isinstance(item.get("v"), str) and item["v"]}, "平台未生成唯一的打印预览地址")
        self.download(url, "pdf", output)

    def choose_template(self, page, template_id):
        result = self.toolbar(page, "form", "bar_print", "selecttplprint")
        selector = self.child(result, "bos_selecttemplate")
        data = self.act(selector, "", "loadData")
        field = single((item for item in objects(data) if item.get("k") == "selecttemplate"),
                       "平台未回显唯一的打印模板选择控件")
        if not any(template_id in row.values() for row in objects(field.get("st"))):
            raise ValueError("当前单据的可用打印模板中没有指定模板")
        changes = []
        if field.get("v") != template_id:
            changes.append({"k": "selecttemplate", "v": template_id, "r": -1})
        filetype = field_value(data, "filetype")
        if filetype and filetype != "pdf":
            changes.append({"k": "filetype", "v": "pdf", "r": -1})
        if changes:
            data = self.act(selector, "", "updateValue", [], [{}, changes])
        if field.get("v") != template_id and field_value(data, "selecttemplate") != template_id:
            raise ValueError("平台未回显指定的打印模板")
        return self.act(selector, "btnconfilm", "click", [], [{}, []])

    def download(self, url, kind, output):
        target = urljoin(self.session.base + "/", url)
        route = urlsplit(target)
        if site_origin(target) != self.session.origin or route.path not in DOWNLOADS[kind] or route.fragment:
            raise ValueError("单据文件地址不属于目标平台的已知下载入口")
        content = bytearray()
        with self.session.session.get(target, stream=True, timeout=self.session.timeout, allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError(f"平台下载返回 HTTP {response.status_code}")
            for chunk in response.iter_content(chunk_size=65536):
                if len(content) + len(chunk) > MAX_FILE:
                    raise ValueError("平台下载超出 50 MB")
                content.extend(chunk)
        verify_file(content, kind)
        if output:
            target = Path(output)
            with TemporaryDirectory(dir=target.parent) as temporary:
                archive = Path(temporary) / "payload"
                with os.fdopen(os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                    stream.write(content)
                os.link(archive, target)
        self.emit({"step": "download-verified", "transport": "cli", "retained": bool(output),
                   "bytes": len(content), "sha256": sha256(content).hexdigest()})


def verify_file(content, kind):
    if kind == "pdf" and content.startswith(b"%PDF-"):
        return
    if kind == "xlsx":
        try:
            with ZipFile(BytesIO(content)) as archive:
                if {"xl/workbook.xml", "[Content_Types].xml"}.issubset(archive.namelist()):
                    return
        except BadZipFile:
            pass
    raise ValueError("平台下载内容与预期单据文件类型不符")
