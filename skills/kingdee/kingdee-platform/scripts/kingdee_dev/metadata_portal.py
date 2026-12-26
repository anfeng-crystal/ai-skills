"""Open a developer portal application using the project's authenticated CLI session."""
from contextlib import contextmanager
from time import monotonic

import environment
from database import dev_settings, production_platform_settings
from platform_auth import acquire_platform


@contextmanager
def open_portal_app(context, timeout):
    import requests
    from dts_transport import form_id, objects

    settings = production_platform_settings if environment.selected == "prod" else dev_settings
    _, origin, account = settings()
    deadline = monotonic() + timeout

    def remaining():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise ValueError("超过操作时限")
        return min(seconds, 20)

    def act(page, control, method, args=None):
        client.timeout = remaining()
        result = client.action(page, control, method, args)
        if any(x.get("a") == "showErrMsg" for x in objects(result)):
            raise ValueError("开发者平台返回错误")
        return result

    try:
        client = acquire_platform(origin, account)
    except requests.RequestException:
        raise ValueError("验证开发者平台会话失败") from None

    with client.session:
        phase = "打开开发者平台"
        try:
            client.timeout = remaining()
            root = client.open({"formId": "pc_devportal_main"})
            app_list = form_id(act(root["pageId"], "", "loadData"), "bos_devportal_bizapplist")
            act(app_list, "", "loadData")
            phase = "进入目标应用"
            selected = act(app_list, "bizcustomlistap", "itemClick", [{
                "bizappid": context["app_id"], "bizcloudid": context["cloud_id"],
                "bizappname": context["app_name"], "bizappnumber": context["app_code"], "isv": context["isv"],
            }, "changeTab_app"])
            pages = form_id(selected, "bos_devportal_bizpagelist")
            act(pages, "", "loadData")
        except (requests.RequestException, ValueError) as error:
            detail = str(error) if type(error) is ValueError else type(error).__name__
            raise ValueError(f"{phase}失败：{detail}") from None
        yield client, pages, act, remaining
