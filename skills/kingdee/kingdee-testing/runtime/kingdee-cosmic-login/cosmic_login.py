#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.8"
# dependencies = ["requests>=2.32,<3", "pycryptodome>=3.20,<4"]
# ///
"""Cosmic console sessions. Keep platform_session.py next to this module for CLI login."""
from __future__ import annotations

import json
import runpy
import sys
import random
import string
import re
import base64
import os
from pathlib import Path

business_session = runpy.run_path(str(Path(__file__).resolve().with_name("kingdee_tls.py")))["business_session"]

try:
    import requests
except ImportError:
    print("ERROR: 缺少 requests，请按脚本声明使用项目虚拟环境或 uv run --no-project --script cosmic_login.py")
    sys.exit(1)

# RSA 加密依赖（优先 pycryptodome，回退 rsa 库）
_RSA_MODE = None
try:
    from Crypto.PublicKey import RSA as _CryptoRSA
    from Crypto.Cipher import PKCS1_v1_5 as _PKCS1
    _RSA_MODE = "pycryptodome"
except ImportError:
    try:
        import rsa as _rsa_lib
        _RSA_MODE = "rsa"
    except ImportError:
        pass


# ═══════════════════════════════════════════════════════════════
# 核心函数
# ═══════════════════════════════════════════════════════════════

def _random_suffix(length: int = 5) -> str:
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))


def _extract_pub_body(raw_or_pem: str) -> str:
    """从 PEM 或脏字符串里抽 base64 体（纯字符，无换行）。"""
    s = raw_or_pem.replace("\\n", "\n").replace("\\r", "").replace("\r", "")
    # 去 PEM 头尾（贪婪到 -----）
    s = re.sub(r"-----BEGIN[^-]+-----", "", s)
    s = re.sub(r"-----END[^-]+-----", "", s)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"[^A-Za-z0-9+/=]", "", s)
    return s


def _encrypt_password(password: str, public_key_pem: str) -> str:
    """RSA PKCS1v1.5 加密密码 → Base64。
    多重兜底：
      1. 优先直接用 PEM 让 pycryptodome import
      2. 失败则抽纯 base64 体，解码 DER 重新构造
      3. 未安装 pycryptodome 时可用 rsa 作为备选后端
    """
    if _RSA_MODE == "pycryptodome":
        # 尝试 1: 直接 PEM
        try:
            key = _CryptoRSA.import_key(public_key_pem)
            cipher = _PKCS1.new(key)
            return base64.b64encode(cipher.encrypt(password.encode("utf-8"))).decode("utf-8")
        except Exception:
            pass

        # 尝试 2: 从 PEM/脏数据抽出 base64 体 → 补 pad → DER 导入
        try:
            body = _extract_pub_body(public_key_pem)
            if body:
                # base64 体长度必须是 4 的倍数，不够补 =
                missing = (-len(body)) % 4
                if missing:
                    body = body + ("=" * missing)
                der = base64.b64decode(body)
                key = _CryptoRSA.import_key(der)
                cipher = _PKCS1.new(key)
                return base64.b64encode(cipher.encrypt(password.encode("utf-8"))).decode("utf-8")
        except Exception:
            pass

    if _RSA_MODE == "rsa":
        try:
            pub_key = _rsa_lib.PublicKey.load_pkcs1_openssl_pem(public_key_pem.encode("utf-8"))
            encrypted = _rsa_lib.encrypt(password.encode("utf-8"), pub_key)
            return base64.b64encode(encrypted).decode("utf-8")
        except Exception:
            pass

    if _RSA_MODE is None:
        raise RuntimeError(
            "RSA 加密库不可用。请安装: pip install pycryptodome 或 pip install rsa"
        )
    raise RuntimeError("RSA 加密失败，请核对公钥格式和加密后端")


def _normalize_pem(raw: str) -> str:
    """确保公钥是标准 PEM 格式。
    无论输入是：
    - 纯 base64 体
    - 有头尾但没换行
    - 头尾+换行但混了 \r
    - JSON 里带转义符 \\n
    都能规范化成 import_key 接受的标准格式。
    """
    if not raw:
        return ""
    raw = raw.strip()

    # 把 JSON 转义过的 \n / \r 还原成真换行
    raw = raw.replace("\\n", "\n").replace("\\r", "").replace("\r", "")

    # 剥头尾 + 所有空白，只留 base64 体
    body = raw
    body = re.sub(r"-----BEGIN[^-]+-----", "", body)
    body = re.sub(r"-----END[^-]+-----", "", body)
    body = re.sub(r"\s+", "", body)

    if not body or len(body) < 50:
        return ""
    # 只保留合法 base64 字符（防止返回里混了奇怪字符）
    body = re.sub(r"[^A-Za-z0-9+/=]", "", body)
    if not body:
        return ""

    # 按 64 字符一行重排
    lines = [body[i:i+64] for i in range(0, len(body), 64)]
    return "-----BEGIN PUBLIC KEY-----\n" + "\n".join(lines) + "\n-----END PUBLIC KEY-----"


def _denied(data: dict) -> bool:
    return (data.get("success") is False or data.get("loginStatus") is False
            or bool(data.get("error"))
            or any(data.get(key) not in (None, "", 0, "0") for key in ("errorcode", "errorCode", "error_code")))


def _dc_id(dc):
    for key in ("id", "accountId", "dcId"):
        value = dc.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            return str(value).strip()
    return ""


def list_datacenters(base_url: str, timeout: int = 15) -> list:
    """获取苍穹数据中心列表，拒绝把错误对象当作唯一租户。"""
    with business_session(requests.Session()) as session:
        resp = session.get(f"{base_url.rstrip('/')}/auth/getAllDatacenters.do", timeout=timeout,
                           allow_redirects=False, headers={"User-Agent": "CosmicLoginSkill/1.0"})
    resp.raise_for_status()
    if resp.status_code != 200:
        raise ValueError("数据中心列表响应异常")
    data = resp.json()
    if isinstance(data, dict):
        if _denied(data):
            raise ValueError("平台拒绝列出数据中心")
        data = data.get("data", data.get("datacenters", [data]))
    if not isinstance(data, list) or any(not isinstance(dc, dict) or not _dc_id(dc) for dc in data):
        raise ValueError("数据中心列表格式异常")
    return data


def login(base_url: str, username: str, password: str,
          account_id: str, language: str = "zh_CN",
          timeout: int = 15, *, session=None) -> dict:
    """
    完整登录流程: getPublicKey → RSA加密 → yzjlogin

    返回:
        {
            "success": bool,
            "cookie": str,
            "csrf_token": str,
            "error": str,
            "account_id": str,
            "user_id": str,
        }
    """
    base_url = base_url.rstrip("/")
    if session is None:
        with business_session(requests.Session()) as owned:
            return login(base_url, username, password, account_id, language, timeout, session=owned)
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, text/plain, */*",
    })

    result = {
        "success": False, "cookie": "", "csrf_token": "",
        "error": "", "account_id": account_id, "user_id": ""
    }

    # ── 参数预校验（防止占位符 / 明显非法值被当真 ──
    if not account_id or not str(account_id).strip():
        result["error"] = "datacenter_id（数据中心 id）为空，请先配置"
        return result
    _aid = str(account_id).strip()
    if _aid.upper().startswith("YOUR_") or _aid == "YOUR_DATACENTER_ID":
        result["error"] = "请为目标环境配置真实的数据中心 id"
        return result
    if not username or str(username).strip().upper().startswith("YOUR_"):
        result["error"] = "请为目标环境配置真实账号"
        return result
    if not password or str(password).strip().upper() == "YOUR_PASSWORD":
        result["error"] = f"password 看起来是占位符，请先填真实密码"
        return result

    # ── Step 1: 获取 RSA 公钥 ──
    access_key = username + _random_suffix(5)
    try:
        pk_resp = session.post(
            f"{base_url}/auth/getPublicKey.do",
            data={"accessKey": access_key, "language": language, "accountId": account_id},
            timeout=timeout, allow_redirects=False,
        )
        pk_resp.raise_for_status()
        if pk_resp.status_code != 200:
            raise ValueError("公钥请求状态异常")
    except (requests.RequestException, ValueError):
        result["error"] = "获取公钥失败，请检查平台地址、网络及登录入口"
        return result

    # 解析公钥
    try:
        pk_data = pk_resp.json()
    except Exception:
        pk_data = {}

    if isinstance(pk_data, dict) and _denied(pk_data):
        result["error"] = "平台拒绝获取公钥，请核对数据中心和账号类型"
        return result

    pem_raw = ""
    if isinstance(pk_data, dict):
        pem_raw = pk_data.get("publicKey", pk_data.get("data", ""))
    elif isinstance(pk_data, str):
        pem_raw = pk_data
    if not pem_raw and "BEGIN PUBLIC KEY" in pk_resp.text:
        pem_raw = pk_resp.text.strip()

    # 预检：取出来的内容必须像 base64 公钥（否则是错误响应被误当公钥）
    pem_raw_str = str(pem_raw or "")
    if pem_raw_str and "BEGIN PUBLIC KEY" not in pem_raw_str:
        # 纯 base64 体场景：检查长度和字符集
        import re as _re
        if not _re.match(r"^[A-Za-z0-9+/=\s]{100,}$", pem_raw_str):
            result["error"] = "平台公钥格式异常"
            return result

    pem = _normalize_pem(pem_raw_str or pk_resp.text.strip())
    if not pem:
        result["error"] = "无法解析 RSA 公钥"
        return result

    # ── Step 2: RSA 加密密码 ──
    try:
        encrypted_pwd = _encrypt_password(password, pem)
    except RuntimeError:
        result["error"] = "RSA 加密库不可用" if _RSA_MODE is None else "密码加密失败，请核对平台公钥"
        return result

    # ── Step 3: 提交登录 ──
    try:
        login_resp = session.post(
            f"{base_url}/auth/yzjlogin.do",
            data={
                "type": "user", "userSourceType": "2",
                "accountId": account_id, "language": language,
                "useraccount": username, "password": encrypted_pwd,
                "accessKey": access_key,
                "redirect": "index.html?formId=pc_main_console",
                "randomCode": "", "isStandard": "true",
                "customDynamicCode": "", "loginType": "1",
            },
            headers={"ajax": "true"},
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.RequestException:
        result["error"] = "登录请求结果未确认，请检查网络和服务状态"
        return result

    # ── Step 4: 解析结果 ──
    if login_resp.status_code not in (200, 302):
        result["error"] = f"登录失败，HTTP {login_resp.status_code}"
        return result

    login_json = {}
    try:
        login_json = login_resp.json()
    except Exception:
        pass

    if isinstance(login_json, dict):
        if login_json.get("errorcode") in ("needVerification", "310", 310):
            result["challenge"] = str(login_json["errorcode"])
            result["error"] = "平台要求验证码" if result["challenge"] == "needVerification" else "账号已有其他设备会话"
            return result
        if _denied(login_json):
            result["error"] = "平台拒绝登录，请核对账号、数据中心和认证方式"
            return result

    # 提取 Cookie
    cookies = session.cookies.get_dict()
    cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
    result["cookie"] = cookie_str

    # 提取 CSRF Token（Cookie → 响应头 → 首页）
    csrf = ""
    for k, v in cookies.items():
        if "csrf" in k.lower():
            csrf = v; break
    if not csrf:
        csrf = login_resp.headers.get("kd-csrf-token", "")
    if not csrf:
        try:
            idx_resp = session.get(f"{base_url}/index.html", timeout=timeout, allow_redirects=False)
            if idx_resp.status_code != 200:
                raise ValueError("未返回首页")
            for pat in [r'kd-csrf-token["\s:=]+["\']([^"\']+)',
                        r'csrf[-_]token["\s:=]+["\']([^"\']+)',
                        r'kdCsrfToken\s*=\s*["\']([^"\']+)']:
                m = re.search(pat, idx_resp.text, re.IGNORECASE)
                if m:
                    csrf = m.group(1); break
            if not csrf:
                csrf = idx_resp.headers.get("kd-csrf-token", "")
        except Exception:
            pass

    result["csrf_token"] = csrf
    result["success"] = bool(cookie_str)
    if isinstance(login_json, dict):
        result["user_id"] = str(login_json.get("userId") or "")

    return result


def auto_login(base_url: str, username: str, password: str,
               account_id: str = "", timeout: int = 15, *, reuse_cli_session: bool = False) -> dict:
    """
    一步登录。account_id 留空时自动检测数据中心。

    返回: {"success", "cookie", "csrf_token", "error", "account_id", "datacenters"}
    """
    if reuse_cli_session:
        from platform_session import platform_base
        try:
            base_url = platform_base(base_url)
        except ValueError:
            return {"success": False, "cookie": "", "csrf_token": "", "error": "苍穹平台地址无效",
                    "account_id": "", "datacenters": []}
    if not account_id:
        try:
            dcs = list_datacenters(base_url, timeout)
        except (requests.RequestException, ValueError):
            return {"success": False, "cookie": "", "csrf_token": "",
                    "error": "获取数据中心失败，请核对地址、网络和响应格式", "account_id": "", "datacenters": []}
        if len(dcs) == 1:
            account_id = _dc_id(dcs[0])
        elif len(dcs) > 1:
            return {"success": False, "cookie": "", "csrf_token": "",
                    "error": f"检测到 {len(dcs)} 个数据中心，请指定 account_id",
                    "account_id": "", "datacenters": dcs}
        else:
            return {"success": False, "cookie": "", "csrf_token": "",
                    "error": "未获取到任何数据中心", "account_id": "", "datacenters": []}

    if reuse_cli_session:
        result = _login_reusing_cli_session(base_url, username, password, account_id, timeout)
    else:
        result = login(base_url, username, password, account_id, timeout=timeout)
    result["datacenters"] = []
    return result


def _login_reusing_cli_session(base_url, username, password, account_id, timeout):
    from platform_session import cache_verified, login as login_with_captcha, reuse

    def status(current, reused):
        with current.session:
            return {"success": True, "cookie": "; ".join(f"{cookie.name}={cookie.value}" for cookie in current.session.cookies),
                    "csrf_token": current.csrf, "account_id": current.account, "user_id": current.user_id,
                    "session_reused": reused, "error": ""}

    try:
        cached = reuse(base_url, account_id, username)
        if cached is not None:
            return status(cached, True)
        if callable(password):
            password = password()
        if not password:
            raise ValueError("没有可用 CLI 会话，请配置 KINGDEE_CLI_PASSWORD 或提供密码")
        with business_session(requests.Session()) as session:
            result = login(base_url, username, password, account_id, timeout=timeout, session=session)
            if result.get("success"):
                verified = cache_verified(base_url, account_id, username, session,
                                          expected_user_id=result.get("user_id") or None)
                return status(verified, False)
        if result.get("challenge") == "needVerification":
            session = login_with_captcha(base_url, account_id, username, password)
            return status(cache_verified(base_url, account_id, username, session), False)
        return result
    except requests.RequestException:
        message = "平台会话请求未确认，请核对网络、服务和访问权限"
    except (OSError, json.JSONDecodeError):
        message = "无法读取或保存私有会话，请检查缓存格式和访问权限"
    except (ValueError, RuntimeError) as error:
        message = str(error)
    return {"success": False, "cookie": "", "csrf_token": "", "account_id": account_id, "error": message}


def _has_identity(value) -> bool:
    return type(value) in (str, int) and bool(value) and bool(str(value).strip())


def check_session(base_url: str, cookie: str, csrf_token: str = "",
                  timeout: int = 8) -> bool:
    """探测兼容身份分支；True 的认证含义仍需目标部署证据。
    False 仅表示未确认有效，不区分过期、网络故障或响应不兼容。
    """
    base_url = base_url.rstrip("/")
    headers = {"Cookie": cookie, "ajax": "true"}
    if csrf_token:
        headers["kd-csrf-token"] = csrf_token
    try:
        with business_session(requests.Session()) as session:
            resp = session.post(
                f"{base_url}/api/login/getUserLanguage.do",
                headers=headers, timeout=timeout, allow_redirects=False,
            )
        media = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if resp.status_code != 200 or media not in ("application/json", "text/json"):
            return False
        data = resp.json()
        if (not isinstance(data, dict) or _denied(data) or data.get("status") is False
                or not _has_identity(data.get("userId"))):
            return False
        if media == "application/json":
            return True

        # This deployment returns text/json with a nonempty userId even to guests.
        # Verify the same cookie against the console without logging in or caching it.
        from platform_session import FormSession
        if not cookie.strip() or not _has_identity(data.get("accountId")):
            return False
        with business_session(requests.Session()) as session:
            session.headers.update(headers)
            console = FormSession(session, base_url, data["accountId"])
            console.timeout = timeout
            config = console.open({"formId": "pc_main_console"})
            return _has_identity(config.get("userId")) and config.get("status") is not False
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════════
# CLI 入口
# ═══════════════════════════════════════════════════════════════

def _field(value):
    return " ".join(str(value).splitlines())


def _dc_lines(datacenters):
    yield f"DATACENTERS_COUNT={len(datacenters)}"
    for dc in datacenters:
        name = dc.get("name", dc.get("dcName", "?"))
        yield f"  DC: id={_field(_dc_id(dc))}  name={_field(name)}"


def _login_output_lines(result: dict) -> list[str]:
    """Build machine-readable CLI output while keeping session material private."""
    if result.get("success"):
        lines = [
            "LOGIN_SUCCESS",
            f"COOKIE_AVAILABLE={bool(result.get('cookie'))}",
            f"CSRF_TOKEN_AVAILABLE={bool(result.get('csrf_token'))}",
            f"ACCOUNT_ID={_field(result.get('account_id', ''))}",
        ]
        if result.get("user_id"):
            lines.append(f"USER_ID={_field(result['user_id'])}")
        if "session_reused" in result:
            lines.append(f"SESSION_REUSED={result['session_reused']}")
        return lines

    lines = [f"LOGIN_FAILED: {result.get('error', '登录失败')}"]
    datacenters = result.get("datacenters") or []
    if datacenters:
        lines.extend(_dc_lines(datacenters))
    return lines


_USAGE = """苍穹控制台页面会话
  python cosmic_login.py <base_url>
  python cosmic_login.py <base_url> <user> - [dc_id]
  python cosmic_login.py --check <base_url> -
用 - 时按需读取 KINGDEE_CLI_PASSWORD 或 KINGDEE_CLI_COOKIE。
CLI 不输出 Cookie 或 CSRF 原值。需要原值时在同一进程调用 auto_login()。"""


def main():
    args = sys.argv[1:]
    if not args or args in (["-h"], ["--help"]):
        print(_USAGE)
        sys.exit(0 if args else 1)
    if args[0] == "--check":
        if len(args) != 3:
            print(_USAGE)
            sys.exit(1)
        cookie = os.environ.get("KINGDEE_CLI_COOKIE") if args[2] == "-" else args[2]
        valid = bool(cookie) and check_session(args[1], cookie)
        print(f"SESSION_VALID={valid}")
        sys.exit(0 if valid else 1)

    if args[0].startswith("-") or len(args) not in (1, 3, 4):
        print("LOGIN_FAILED: 请核对参数，使用 --help 查看用法")
        sys.exit(1)
    url = args[0]
    if len(args) == 1:
        try:
            for line in _dc_lines(list_datacenters(url)):
                print(line)
        except (requests.RequestException, ValueError):
            print("ERROR: 获取数据中心失败，请核对地址、网络和响应格式")
            sys.exit(1)
        sys.exit(0)

    password = (lambda: os.environ.get("KINGDEE_CLI_PASSWORD")) if args[2] == "-" else args[2]
    dc_id = args[3] if len(args) == 4 else ""
    result = auto_login(url, args[1], password, dc_id, reuse_cli_session=True)
    for line in _login_output_lines(result):
        print(line)
    if not result.get("success"):
        sys.exit(1)


if __name__ == "__main__":
    main()
