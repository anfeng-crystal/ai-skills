"""Import ordinary page metadata through the authenticated developer portal."""
from hashlib import sha256
import json
import re
import secrets
from pathlib import Path
from time import sleep

from metadata_portal import open_portal_app


def invoke_cli(mode, timeout, *, context, path=None, sha256_digest=None, expected_files=None, emit):
    import requests
    from dts_transport import form_id, objects

    phase = "准备导入会话"
    submitted = False

    try:
        with open_portal_app(context, timeout) as (client, pages, act, remaining):
            phase = "打开目标功能分组的导入窗口"
            opened = act(pages, "bizcustomlistap", "itemClick", [{
                "appid": context["app_id"], "selectedunitid": context["unit_id"],
            }, "importpage"])
            wizard = form_id(opened, "bos_devp_importpage")
            loaded = act(wizard, "", "loadData")
            if not context["unit_name"] or context["unit_name"] not in json.dumps(loaded, ensure_ascii=False):
                raise ValueError("导入窗口回显的功能分组与预检不符")
            emit({"step": "metadata-session", "transport": "cli",
                  "app": context["app_code"], "unit": context["unit_name"]})
            if mode == "session":
                return []
            phase = "暂存导入 ZIP"
            upload_zip(client, act, wizard, Path(path), sha256_digest, remaining)
            emit({"step": "uploaded", "transport": "cli"})
            phase = "提交导入"
            remaining()
            submitted = True
            result = act(wizard, "importbizpage", "click")
            progress = form_id(result, "bos_devp_asynimportpage")
            phase = "等待并读取导入结果"
            act(progress, "", "loadData")
            while True:
                result = act(progress, "progressbarap", "getPercent")
                if any(x.get("percent") == 100 for x in objects(result)):
                    summary = form_id(result, "bos_devp_importpagemsg")
                    loaded = act(summary, "", "loadData")
                    counts = import_counts(loaded, expected_files)
                    emit(counts)
                    return [counts]
                sleep(min(0.7, remaining()))
    except (ValueError, requests.RequestException, OSError) as error:
        detail = str(error) if type(error) is ValueError else type(error).__name__
        recovery = "请回读设计态和导入记录，再决定是否重试" if submitted else "本次未提交导入"
        raise ValueError(f"{phase}失败：{detail}。{recovery}") from None


def upload_zip(client, act, wizard, path, digest, remaining):
    key = "attachmentpanelap"
    content = path.read_bytes()
    if sha256(content).hexdigest() != digest:
        raise ValueError("ZIP 在预检后发生变化")
    mime = "application/zip"
    file = {"uid": secrets.token_hex(23), "name": path.name, "size": len(content), "type": mime}
    act(wizard, key, "beforeUpload", [[file]])
    response = client.session.post(
        client.base + "/attachment/uploadFile.do",
        data={"urlType": "pc", "key": "1_" + key, "url": path.name, "appId": "bos",
              "fId": "bos_devp_importpage", "pageId": wizard},
        files={"file": (path.name, content, mime)},
        headers={"kd-csrf-token": client.csrf, "x-requested-with": "XMLHttpRequest"},
        timeout=remaining(), allow_redirects=False,
    )
    if response.status_code != 200:
        raise ValueError(f"平台文件服务返回 HTTP {response.status_code}")
    staged = response.json()
    if (not isinstance(staged, dict) or staged.get("status") != "success" or
            str(staged.get("size")) != str(len(content)) or not isinstance(staged.get("url"), str) or not staged["url"]):
        raise ValueError("平台文件服务未确认 ZIP 完整暂存")
    now = path.stat().st_mtime_ns // 1_000_000
    file.update(status="success", url=staged["url"], lastModified=now, uploadTime=now,
                createdate=now, createtime=now, creator=staged.get("creator") or {})
    act(wizard, key, "upload", [[file]])


def import_counts(result, expected_files):
    text = json.dumps(result, ensure_ascii=False)
    success = re.findall(r"成功[：:]\s*(\d+)\s*个文件", text)
    failed = re.findall(r"失败[：:]\s*(\d+)\s*个文件", text)
    if set(success) != {str(expected_files)} or set(failed) - {"0"}:
        raise ValueError("平台成功文件数与 ZIP 主文件数不一致或存在失败文件")
    return {"step": "import-completed", "files": expected_files, "failed": 0}
