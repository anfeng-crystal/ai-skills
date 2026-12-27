"""Bounded native requests using the selected platform identity and form protocol."""
from contextlib import contextmanager
from time import monotonic

import environment
import database
from platform_auth import acquire_platform, platform_credentials, session_module


class NativeSession:
    def __init__(self, client, origin, deadline):
        self._client = client
        self.origin = origin
        self.deadline = deadline
        self.session = client.session
        self.user_id = client.user_id
        self.environment = environment.selected

    @property
    def base(self):
        return self._client.base

    @property
    def csrf(self):
        return self._client.csrf

    @property
    def timeout(self):
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise ValueError("已超过本次平台操作时限")
        return min(20, remaining)

    def _request(self, callback, *args, **kwargs):
        import requests

        if environment.selected != self.environment:
            raise ValueError("已建立的原生会话不能切换环境")
        self._client.timeout = self.timeout
        try:
            return callback(*args, **kwargs)
        except requests.RequestException:
            # The response may be lost after the server commits. Never replay.
            raise ValueError("平台请求未确认，请按原目标回读后再决定是否重试") from None

    def close_page(self, page_id, app_id, *, discard=False):
        # A timed-out operation must not prevent releasing this page's edit lock.
        # Give only close and its known discard prompt a separate, bounded deadline.
        from dts_transport import objects

        from copy import copy

        cleanup = copy(self)
        cleanup.deadline = monotonic() + 6
        result = cleanup.action(page_id, "", "close", app_id=app_id)
        if not discard:
            return
        prompts = [x for x in objects(result) if x.get("id") and "msg" in x]
        if len(prompts) != 1 or prompts[0]["id"] != "continue_close":
            return
        prompt = prompts[0]
        if str(prompt["msg"]).replace("\n", "").replace("\r", "") == (
                "检测到您有更改内容，是否不保存直接退出？若不保存，将丢失这些更改。"):
            cleanup.action(page_id, "", "afterConfirm", [prompt["id"], 6, prompt.get("callbackValue") or ""],
                           [{}, []], app_id=app_id)

    def open(self, params, *, expect_app=None):
        result = self._request(self._client.open, params)
        if expect_app is not None and result.get("appId") != expect_app:
            raise ValueError("平台实际应用与目标应用不一致")
        return result

    def action(self, page_id, key, method, args=None, post_data=None, *, app_id="bos"):
        from dts_transport import objects

        result = self._request(self._client.action, page_id, key, method, args, post_data, app_id=app_id)
        if any(x.get("a") == "showErrMsg" for x in objects(result)):
            raise ValueError(f"平台原生操作 {method} 返回错误，请核对目标状态及平台日志")
        return result


@contextmanager
def native_session(timeout, *, reuse_only=True):
    import requests

    _, origin, account = database.platform_settings()
    deadline = monotonic() + timeout
    try:
        if reuse_only:
            username, _ = platform_credentials()
            client = session_module().reuse(origin, account, username)
            if client is None:
                raise ValueError("目标环境没有可复用的已验证会话，未重新登录")
        else:
            client = acquire_platform(origin, account)
    except requests.RequestException:
        raise ValueError("验证目标环境平台会话失败") from None
    with client.session:
        yield NativeSession(client, origin, deadline)
