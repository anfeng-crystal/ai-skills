"""Reuse verified Cosmic CLI sessions and perform signed native form requests."""
import base64
from contextlib import contextmanager
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import string
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

import requests

SKILL_ROOT = Path(__file__).resolve().parent
# Also loaded directly by file path from the platform CLI.
business_session = runpy.run_path(str(SKILL_ROOT / "kingdee_tls.py"))["business_session"]


class SessionExpired(ValueError):
    pass


def platform_base(url):
    parsed = urlsplit(url.rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("苍穹平台地址无效")
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path or '/ierp'}"


def session_target(url):
    base = platform_base(url)
    return base[:-5] if urlsplit(base).path == "/ierp" else base


def cache_path(origin, account, username):
    key = hashlib.sha256((origin + "\0" + str(account) + "\0" + username).encode()).hexdigest()
    cache = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CACHE_HOME")
    default = (Path(cache) if cache else Path.home() / ".cache") / "kingdee-dev" / "sessions"
    directory = Path(os.environ["KINGDEE_CLI_SESSION_DIR"]).expanduser() if os.environ.get("KINGDEE_CLI_SESSION_DIR") else default
    return directory / (key + ".json")


def existing_path(path):
    """Consult one legacy location only when no explicit current store was requested."""
    if os.environ.get("KINGDEE_CLI_SESSION_DIR") or os.path.lexists(path):
        return path
    configured = os.environ.get("KINGDEE_LEGACY_SESSION_DIR")
    if configured:
        return Path(configured).expanduser() / path.name
    # Only a known source layout can identify a checkout. Never search the current project.
    parent = SKILL_ROOT.parent
    skills = parent.parent if parent.name == "kingdee" else parent
    if skills.name == "skills" and (skills.parent / ".git").exists():
        old = skills.parent / ".kingdee-cli-sessions" / path.name
        if os.path.lexists(old):
            return old
    return Path.home() / ".cache" / "kingdee-cli-sessions" / path.name


def _cookies(session):
    return [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path,
             "secure": c.secure, "expires": c.expires} for c in session.cookies]


@contextmanager
def _cache_lock(path):
    # Lock a stable sibling, not the file replaced on each successful refresh.
    lock = path.with_suffix(".lock")
    if lock.is_symlink():
        raise ValueError("CLI 会话锁路径无效")
    with lock.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        yield


def save_session(path, session, user_id, *, previous_cookies=None):
    cookies = _cookies(session)
    if not cookies or not user_id:
        raise ValueError("缺少可保存的已验证会话")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_directory(path.parent)
    with _cache_lock(path):
        previous = _read_entry(path)
        if previous and previous["user_id"] != str(user_id):
            raise ValueError("新会话与原有 CLI 身份不匹配，未替换原缓存")
        if previous_cookies is not None and (not previous or previous["cookies"] != previous_cookies):
            raise ValueError("CLI 会话在验证期间发生变化，请重新核对")
        _write_entry(path, cookies, str(user_id))


def _write_entry(path, cookies, user_id):
    fd, name = tempfile.mkstemp(prefix=".session-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "scope": path.stem, "user_id": user_id, "cookies": cookies}, stream)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _unsafe_permissions(info):
    # Windows mode bits do not represent the user ACL. Do not follow junctions.
    if os.name == "nt":
        return bool(info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return bool(info.st_mode & 0o077)


def _check_directory(directory):
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or _unsafe_permissions(info):
        raise ValueError("CLI 会话目录权限须为 700")


def _read_entry(path):
    try:
        _check_directory(path.parent)
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or _unsafe_permissions(info):
        raise ValueError("CLI 会话文件须为权限 600 的普通文件")
    entry = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(entry, list):
        # Legacy cookies have no verified owner. Leave them unused until a
        # successful, independently authenticated session replaces this file.
        return None
    if (not isinstance(entry, dict) or entry.get("version") != 1 or entry.get("scope") != path.stem
            or not isinstance(entry.get("user_id"), str) or not entry["user_id"]
            or not isinstance(entry.get("cookies"), list) or not entry["cookies"]):
        raise ValueError("CLI 会话缓存缺少身份或不属于当前站点、数据中心和账号")
    return entry


def load_session(path):
    entry = _read_entry(path)
    if entry is None:
        return None
    session = business_session(requests.Session())
    try:
        session.headers.update({"User-Agent": "Mozilla/5.0", "ajax": "true"})
        for cookie in entry["cookies"]:
            session.cookies.set(**cookie)
    except (TypeError, ValueError, KeyError, AttributeError):
        session.close()
        raise ValueError("CLI 会话缓存的 Cookie 格式无效") from None
    return session, entry["user_id"]


def captcha_candidate(content, project_root):
    interpreter = os.environ.get("KINGDEE_CAPTCHA_PYTHON") or str(project_root / "monitor-tools" / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    # A separately installed plugin can live outside the login skill's parent.
    configured = os.environ.get("KINGDEE_OBSERVABILITY_SKILL")
    base = SKILL_ROOT / "runtime"
    if SKILL_ROOT.parent.name == "runtime" and (SKILL_ROOT / "guide.md").is_file():
        base = SKILL_ROOT.parent
    observation = Path(configured).expanduser() if configured else base / "kingdee-observability"
    helper = observation / "scripts" / "monitor-captcha-ocr.py"
    if not helper.is_file():
        raise ValueError("当前验证步骤缺少 kingdee-observability 辅助文件，请安装该组件并用 KINGDEE_OBSERVABILITY_SKILL 指向其目录")
    if not Path(interpreter).is_file():
        raise ValueError("当前验证步骤缺少 Python 运行环境，请配置 KINGDEE_CAPTCHA_PYTHON")
    with tempfile.TemporaryDirectory(prefix="kingdee-captcha-") as directory:
        path = Path(directory) / "captcha.jpg"
        path.write_bytes(content)
        result = subprocess.run([interpreter, str(helper), str(path)], capture_output=True, text=True, timeout=30)
    answer = result.stdout.strip()
    return answer if result.returncode == 0 and re.fullmatch(r"[A-Za-z0-9]{4}", answer) else None


def login(origin, account, username, password, *, project_root=None, allow_kick=False, attempts=4):
    """Authenticate using the target's own challenge; never cache session material."""
    helper = SKILL_ROOT / "cosmic_login.py"
    spec = importlib.util.spec_from_file_location("kingdee_dts_login_helper", helper)
    if not spec or not spec.loader:
        raise ValueError("缺少 kingdee-cosmic-login 密码加密模块")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    base = platform_base(origin)
    session = business_session(requests.Session())
    try:
        return _authenticate(session, module, base, account, username, password, project_root, allow_kick, attempts)
    except Exception:
        session.close()
        raise


def _authenticate(session, module, base, account, username, password, project_root, allow_kick, attempts):
    session.headers.update({"User-Agent": "Mozilla/5.0", "ajax": "true"})

    def post(path, data):
        response = session.post(base + path, data=data, timeout=15, allow_redirects=False)
        if 300 <= response.status_code < 400:
            raise ValueError("平台登录返回意外重定向")
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("平台登录响应格式无效")
        return result

    def submit(challenge, answer, random_code="", kick=False):
        access = username + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(5))
        key = post("/auth/getPublicKey.do", {"accessKey": access, "language": "zh_CN", "accountId": account})
        if key.get("success") is not True or not key.get("publicKey"):
            raise ValueError("平台未返回有效登录公钥")
        encrypted = module._encrypt_password(password, module._normalize_pem(key["publicKey"]))
        data = {"type": "user", "userSourceType": "2", "accountId": account, "language": "zh_CN",
                "useraccount": username, "password": encrypted, "accessKey": access,
                "redirect": "index.html?formId=pc_main_console", "randomCode": random_code,
                "isStandard": "true", "customDynamicCode": "", "loginType": "1",
                "verifycode": answer, "loginid": challenge}
        if kick:
            data["isKickedOut"] = "1"
        return post("/auth/yzjlogin.do", data)

    for _ in range(attempts):
        challenge = post("/auth/verifyCode.do", {"phone": username, "v": secrets.token_hex(4), "language": "zh_CN"})
        try:
            image = challenge["content"]
            if not isinstance(image, str) or not image.startswith("data:image/") or len(image) > 1024 * 1024:
                raise ValueError()
            content = base64.b64decode(image.split(",", 1)[1], validate=True)
            identifier = challenge["loginId"]
        except (KeyError, ValueError, TypeError, IndexError):
            raise ValueError("平台验证码响应无效") from None
        answer = captcha_candidate(content, project_root or Path.cwd())
        if not answer:
            continue
        result = submit(identifier, answer)
        if str(result.get("errorcode")) == "310":
            if not allow_kick:
                raise ValueError("账号已在其他设备登录；需明确授权后才能挤下已有会话")
            result = submit(identifier, answer, result.get("randomCode", ""), True)
        code = str(result.get("errorcode", ""))
        if code == "0" and result.get("success") is not False and session.cookies:
            return session
        if code != "1":
            safe_code = code if re.fullmatch(r"[0-9]{1,8}", code) else "unknown"
            raise ValueError(f"平台登录未完成（错误码 {safe_code}）")
    raise ValueError("图形验证码未通过，已停止登录")


class FormSession:
    """Signed form transport using the session's CSRF token, kept in memory."""

    def __init__(self, session, origin, account, *, expected_user_id=None):
        self.session = session
        self.base = platform_base(origin)
        self.account = str(account)
        self.csrf = None
        self.user_id = None
        self._expected_user_id = expected_user_id
        self.timeout = 30

    def open(self, parameters):
        # A failed open must not leave the previous form's signing token active.
        self.csrf = None
        response = self.session.post(self.base + "/form/getConfig.do", data={"params": json.dumps(parameters)},
                                     timeout=self.timeout, allow_redirects=False)
        if response.status_code == 401:
            raise SessionExpired("CLI 平台会话已失效")
        if 300 <= response.status_code < 400:
            raise ValueError("平台会话校验返回意外重定向")
        response.raise_for_status()
        config = response.json()
        if (isinstance(config, dict) and config.get("success") is False and
                str(config.get("error_code")) == "100" and "会话缓存丢失" in str(config.get("error_desc", ""))):
            raise SessionExpired("CLI 平台会话已失效")
        if (not isinstance(config, dict) or config.get("success") is False
                or config.get("loginStatus") is False or config.get("error")
                or any(config.get(k) not in (None, "", 0, "0") for k in ("error_code", "errorCode", "errorcode"))
                or str(config.get("accountId")) != self.account
                or not config.get("userId") or config.get("formId") != parameters.get("formId")
                or not config.get("pageId")):
            raise ValueError("平台身份、数据中心或表单与配置不匹配")
        user_id = str(config["userId"])
        if self._expected_user_id is not None and user_id != self._expected_user_id:
            raise ValueError("平台用户与已验证的 CLI 会话身份不匹配")
        csrf = response.headers.get("kd-csrf-token")
        if not csrf:
            raise ValueError("平台未返回表单会话 CSRF 信息")
        self._expected_user_id = self.user_id = user_id
        self.csrf = csrf
        return config

    def action(self, page_id, key, method, args=None, post_data=None, *, app_id="bos"):
        if not self.csrf:
            raise ValueError("表单会话尚未初始化")
        params = json.dumps([{"key": key, "methodName": method, "args": args or [],
                              "postData": post_data or []}], ensure_ascii=False, separators=(",", ":"))
        timestamp = str(int(time.time() * 1000))
        nonce = secrets.token_hex(16)
        # The native server validates a SHA-256 digest of the first 300 UTF-16 code units.
        prefix = params.encode("utf-16-le", "surrogatepass")[:600].decode("utf-16-le", "surrogatepass")
        signature = hashlib.sha256((timestamp + self.csrf + nonce + prefix).encode("utf-8", "replace")).hexdigest() + nonce
        try:
            response = self.session.post(self.base + "/form/batchInvokeAction.do", data={
                "pageId": page_id, "appId": app_id, "params": params,
            }, headers={"kd-csrf-token": self.csrf, "client-start-time": timestamp, "signature": signature},
                timeout=self.timeout, allow_redirects=False)
            if 300 <= response.status_code < 400:
                raise ValueError("表单动作返回重定向，结果未确认")
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, list):
                raise ValueError("平台拒绝表单动作或返回格式无效")
        except Exception:
            # A lost response may follow a committed write. Never replay it here.
            self.csrf = None
            raise
        return result


def acquire(origin, account, username, password_provider, *, allow_kick=False, project_root=None):
    """Reuse a verified identity or request credentials for a fresh login."""
    current = reuse(origin, account, username)
    if current is not None:
        return current
    password = password_provider()
    if not password:
        raise ValueError("未配置平台登录密码")
    session = login(origin, account, username, password, allow_kick=allow_kick, project_root=project_root)
    return cache_verified(origin, account, username, session)


def reuse(origin, account, username):
    path = cache_path(session_target(origin), account, username)
    source = existing_path(path)
    cached = load_session(source)
    if cached is not None:
        session, expected_user_id = cached
        current = FormSession(session, origin, account, expected_user_id=expected_user_id)
        try:
            previous = _cookies(session)
            current.open({"formId": "pc_main_console"})
            if source != path:
                # Publish only an independently verified owner. Never replace a concurrent login.
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                _check_directory(path.parent)
                with _cache_lock(path):
                    if os.path.lexists(path) or _read_entry(source) != {
                            "version": 1, "scope": path.stem, "user_id": expected_user_id, "cookies": previous}:
                        raise ValueError("CLI 会话在验证期间发生变化，请重新核对")
                    _write_entry(path, _cookies(session), current.user_id)
            elif _cookies(session) != previous:
                save_session(path, session, current.user_id, previous_cookies=previous)
            return current
        except SessionExpired:
            session.close()
        except Exception:
            session.close()
            raise
    return None


def cache_verified(origin, account, username, session, *, expected_user_id=None):
    try:
        current = FormSession(session, origin, account, expected_user_id=expected_user_id)
        current.open({"formId": "pc_main_console"})
        save_session(cache_path(session_target(origin), account, username), session, current.user_id)
    except Exception:
        session.close()
        raise
    return current
