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
    from dotenv import dotenv_values

    prefix = f"KINGDEE_{environment.selected.upper()}_"
    user_key, password_key = prefix + "USERNAME", prefix + "PASSWORD"
    path = environment.PROJECT_ROOT / ".env"
    local = dotenv_values(path, interpolate=False) if path.is_file() else {}
    local_user = (local.get(user_key) or "").strip()
    username = os.environ.get(user_key, local_user).strip()
    if not username:
        raise ValueError(f"请在进程环境或项目 .env 配置 {user_key}")

    def password():
        value = os.environ.get(password_key)
        if value is None and username == local_user:
            value = local.get(password_key)
        if not value:
            raise ValueError(f"无可复用的平台会话，请为当前账号在进程环境或项目 .env 配置 {password_key}")
        return value

    return username, password


def acquire_platform(origin, account, *, credentials=None):
    username, password = credentials or platform_credentials()
    prefix = f"KINGDEE_{environment.selected.upper()}_"
    session = session_module()
    return session.acquire(origin, account, username, password,
                           allow_kick=os.environ.get(prefix + "ALLOW_SESSION_TAKEOVER") == "1",
                           project_root=environment.PROJECT_ROOT)


def browser_session_cache(origin, account):
    """Called only after the browser confirms there is no active login."""
    import requests

    try:
        credentials = platform_credentials()
        current = acquire_platform(origin, account, credentials=credentials)
        with current.session:
            response = current.session.get(current.base + "/api/login/getUserLanguage.do", timeout=10, allow_redirects=False)
            identity = response.json() if response.status_code == 200 else None
            user = identity.get("userId") if isinstance(identity, dict) else None
            if not user or str(user) != current.user_id or str(identity.get("accountId")) != str(account):
                raise ValueError("CLI 会话未返回可用于浏览器核对的身份")
            module = session_module()
            username, _ = credentials
            path = module.cache_path(module.session_target(origin), account, username)
            return {"path": str(path), "scope": path.stem, "userId": current.user_id}
    except requests.RequestException:
        raise ValueError("平台登录或验证会话请求失败") from None
