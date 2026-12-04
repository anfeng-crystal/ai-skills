"""Native ISC service flow DTS actions over a verified CLI session."""
import os
import re
import secrets
from time import time
from urllib.parse import urljoin, urlsplit

import requests

import environment
from database import cursor, dev_settings, production_platform_settings
from dts_session import acquire
from operation_routes import read_entity_bindings

FLOW = "isc_service_flow"
TREE = "isc_service_flow_tree"
IMPORT = "isc_dts_imp"
JOB = "isc_job_executor"
APP = "iscb"


def objects(value):
    if isinstance(value, dict):
        yield value
        children = value.values()
    elif isinstance(value, list):
        children = value
    else:
        return
    for child in children:
        yield from objects(child)


def only(values, explanation):
    rows = list(dict.fromkeys(values))
    if len(rows) != 1:
        raise ValueError(explanation)
    return rows[0]


def form_id(result, form):
    return only((x["pageId"] for x in objects(result) if x.get("formId") == form and isinstance(x.get("pageId"), str)),
                f"平台未返回唯一的 {form} 页面")


def field(result, key):
    return only((x["v"] for x in objects(result) if x.get("k") == key and isinstance(x.get("v"), str)),
                f"平台未返回唯一的 {key} 值")


def menu_parameters():
    with cursor() as query:
        binding = read_entity_bindings(query, {FLOW}).get(FLOW)
    if binding != {"app": APP, "form": TREE, "entity": FLOW}:
        raise ValueError("目标环境服务流程菜单不匹配，未调用 DTS 动作")
    return {"formId": TREE, "billFormId": FLOW, "type": "list"}


class DtsTransport:
    def __init__(self, timeout):
        self.params = menu_parameters()
        profile = production_platform_settings if environment.selected == "prod" else dev_settings
        _, self.origin, account = profile()
        flag = f"KINGDEE_{environment.selected.upper()}_"
        username = os.environ.get(flag + "USERNAME", "").strip()
        if not username:
            raise ValueError(f"请配置 {flag}USERNAME 以识别可复用会话")
        try:
            self.client = acquire(self.origin, account, username, lambda: os.environ.get(flag + "PASSWORD"),
                                  allow_kick=os.environ.get(flag + "ALLOW_SESSION_TAKEOVER") == "1")
        except requests.RequestException:
            raise ValueError("平台登录或验证会话请求失败") from None
        self.client.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.session.close()

    def act(self, page, control, method, args=None, post_data=None):
        try:
            response = self.client.action(page, control, method, args, post_data, app_id=APP)
        except requests.RequestException:
            raise ValueError(f"平台未确认 {method} 请求结果") from None
        if any(x.get("a") == "showErrMsg" for x in objects(response)):
            raise ValueError(f"平台原生动作 {method} 返回错误，请核对 DEV 或生产日志")
        return response

    def open_list(self):
        try:
            config = self.client.open(self.params)
        except requests.RequestException:
            raise ValueError("读取平台服务流程列表配置失败") from None
        if config.get("appId") != APP:
            raise ValueError("平台未将服务流程列表路由到 iscb")
        page = config["pageId"]
        result = self.act(page, "", "loadData")
        return page, result

    @staticmethod
    def flow_grid(result):
        grids = [x for x in objects(result) if isinstance(x.get("dataindex"), dict)
                 and {"number", "name", FLOW + "_id"} <= x["dataindex"].keys() and isinstance(x.get("rows"), list)]
        if len(grids) != 1:
            raise ValueError("平台未返回服务流程实体的唯一列表")
        return grids[0]

    def locate(self, page, result, code, identifier):
        grid = self.flow_grid(result)
        pages = min(int(grid.get("realPageCount", 1)), 100)
        for index in range(pages or 1):
            if index:
                grid = self.flow_grid(self.act(page, "billlistap", "setPageIndex", [index + 1]))
            fields = grid["dataindex"]
            matches = [row for row in grid["rows"] if row[fields["number"]] == code]
            if not matches:
                continue
            if len(matches) != 1 or str(matches[0][fields[FLOW + "_id"]]) != str(identifier):
                raise ValueError("平台目标编码及内码与数据库回读不一致")
            return matches[0], fields
        raise ValueError("服务流程列表在检查范围内没有返回指定编码")

    def require_visible(self, page, result, code, identifier):
        self.locate(page, result, code, identifier)

    def select(self, page, result, code, identifier):
        row, fields = self.locate(page, result, code, identifier)
        post = [{"billlistap": {"fieldKey": "0", "row": row[0], "selRows": [row[0]],
                               "selDatas": [[str(identifier), code, row[fields["name"]], None]],
                               "isClientNewRow": False, "clientNewRows": ""}}, []]
        self.act(page, "billlistap", "entryRowClick", [row[0], "__selectByCheckBox__"], post)
        return post

    def download(self, result, limit):
        url = only((x["p"][0] for x in objects(result) if x.get("a") == "openUrl" and x.get("p")
                    and isinstance(x["p"][0], str)), "平台未返回唯一的 DTS 下载地址")
        target = urljoin(self.origin + "/ierp/", url)
        parsed = urlsplit(target)
        if f"{parsed.scheme}://{parsed.netloc}" != self.origin or parsed.path != "/ierp/tempfile/download.do":
            raise ValueError("DTS 下载地址不属于当前平台文件服务")
        try:
            with self.client.session.get(target, timeout=self.client.timeout, stream=True, allow_redirects=False) as response:
                if response.status_code != 200:
                    raise ValueError(f"DTS 下载失败（HTTP {response.status_code}）")
                data = bytearray()
                for chunk in response.iter_content(chunk_size=131072):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("DTS 下载超过 50 MB")
            return bytes(data)
        except requests.RequestException:
            raise ValueError("DTS 下载请求失败") from None

    def open_import(self, page):
        if environment.selected != "dev":
            raise ValueError("DTS 导入须使用 DEV")
        opened = self.act(page, "toolbarap", "itemClick", ["import_flow", "import_flow"], [{}, []])
        wizard = form_id(opened, IMPORT)
        loaded = self.act(wizard, "", "loadData")
        number = field(loaded, "billno")
        if not re.fullmatch(r"[A-Za-z0-9-]{4,32}", number):
            raise ValueError("DEV 导入向导未返回有效批号")
        return wizard, number

    def upload(self, wizard, name, content):
        key = "attachmentpanel"
        mime = "application/octet-stream"
        file = {"uid": secrets.token_hex(23), "name": name, "size": len(content), "type": mime}
        self.act(wizard, key, "beforeUpload", [[file]])
        try:
            response = self.client.session.post(self.client.base + "/attachment/uploadFile.do", data={
                "urlType": "pc", "key": "1_" + key, "url": name, "appId": APP, "fId": IMPORT, "pageId": wizard,
            }, files={"file": (name, content, mime)}, headers={"kd-csrf-token": self.client.csrf,
                "x-requested-with": "XMLHttpRequest"}, timeout=self.client.timeout, allow_redirects=False)
            if response.status_code != 200:
                raise ValueError(f"DEV 文件服务返回 HTTP {response.status_code}")
            staged = response.json()
        except requests.RequestException:
            raise ValueError("DEV 文件上传响应无效") from None
        if (not isinstance(staged, dict) or staged.get("status") != "success" or
                str(staged.get("size")) != str(len(content)) or not isinstance(staged.get("url"), str) or not staged["url"]):
            raise ValueError("DEV 文件服务未确认 DTS 完整暂存")
        now = int(time() * 1000)
        file.update(status="success", url=staged["url"], lastModified=now, uploadTime=now,
                    createdate=now, createtime=now, creator=staged.get("creator") or {})
        self.act(wizard, key, "upload", [[file]])

    def start_job(self, wizard, button, operation, confirmation, text):
        result = self.act(wizard, "tbmain", "itemClick", [button, operation], [{}, []])
        prompts = [x for x in objects(result) if x.get("id") == confirmation and text in str(x.get("msg", ""))]
        if len(prompts) != 1:
            raise ValueError("DEV 未返回指定的原生 DTS 操作确认")
        result = self.act(wizard, "", "afterConfirm", [confirmation, 6, prompts[0].get("callbackValue") or ""], [{}, []])
        return form_id(result, JOB)

    def reopen_parsed(self, task, code):
        try:
            config = self.client.open({"formId": IMPORT, "pkId": task["id"]})
        except requests.RequestException:
            raise ValueError(f"DEV 未能打开已解析批号 {task['task']}") from None
        if config.get("appId") != APP:
            raise ValueError("DEV 导入任务未路由到 iscb")
        page = config["pageId"]
        loaded = self.act(page, "", "loadData")
        grids = [x["data"] for x in objects(loaded) if x.get("k") == "main_resources" and isinstance(x.get("data"), dict)]
        if len(grids) != 1 or not isinstance(grids[0].get("rows"), list):
            raise ValueError("DEV 导入任务未回显主资源表格")
        col = grids[0].get("dataindex", {}).get("main_res_number")
        if (field(loaded, "billno") != task["task"] or field(loaded, "state") != "READY" or
                field(loaded, "progress") != "PARSED" or col is None or [row[col] for row in grids[0]["rows"]] != [code]):
            raise ValueError(f"DEV 导入页面与已核对批号 {task['task']} 不一致")
        return page
