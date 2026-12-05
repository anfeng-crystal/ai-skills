"""Use the shared Cosmic session store from the installed login skill."""
import importlib.util
import os
from functools import lru_cache
from pathlib import Path

import environment
from database import SKILL_ROOT

BROWSER_SESSION_SCRIPT = Path(__file__).with_name("browser_session.mjs")


@lru_cache(maxsize=1)
def session_module():
    package = Path(os.environ.get("KINGDEE_LOGIN_SKILL", SKILL_ROOT.parent / "kingdee-cosmic-login")).expanduser()
    source = package / "platform_session.py"
    if not source.is_file():
        raise ValueError("请安装包含 platform_session.py 的 kingdee-cosmic-login Skill")
    spec = importlib.util.spec_from_file_location("kingdee_platform_session", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def platform_credentials():
    return f"KINGDEE_{environment.selected.upper()}_"


def acquire_platform(origin, account):
    prefix = platform_credentials()
    username = os.environ.get(prefix + "USERNAME", "").strip()
    if not username:
        raise ValueError(f"请配置 {prefix}USERNAME 以识别可复用会话")
    session = session_module()
    return session.acquire(origin, account, username, lambda: os.environ.get(prefix + "PASSWORD"),
                           allow_kick=os.environ.get(prefix + "ALLOW_SESSION_TAKEOVER") == "1",
                           project_root=environment.PROJECT_ROOT)


def browser_session_cache(origin, account):
    """Called only after the browser confirms there is no active login."""
    import requests

    try:
        current = acquire_platform(origin, account)
        with current.session:
            response = current.session.get(current.base + "/api/login/getUserLanguage.do", timeout=10, allow_redirects=False)
            identity = response.json() if response.status_code == 200 else None
            user = identity.get("userId") if isinstance(identity, dict) else None
            if not user or str(user) != current.user_id or str(identity.get("accountId")) != str(account):
                raise ValueError("CLI 会话未返回可用于浏览器核对的身份")
            module = session_module()
            username = os.environ[platform_credentials() + "USERNAME"].strip()
            path = module.cache_path(module.session_target(origin), account, username)
            return {"path": str(path), "scope": path.stem, "userId": current.user_id}
    except requests.RequestException:
        raise ValueError("平台登录或验证会话请求失败") from None
