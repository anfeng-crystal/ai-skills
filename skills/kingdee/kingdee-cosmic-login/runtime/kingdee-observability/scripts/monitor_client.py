#!/usr/bin/env python3
"""Monitor HTTP client: login, captcha, session cache and read-only queries."""
from __future__ import annotations

import base64
import http.cookiejar
import json
import os
import re
import secrets
import string
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from kingdee_tls import BusinessHTTPS

try:
    SHANGHAI = ZoneInfo('Asia/Shanghai')
except Exception:
    SHANGHAI = timezone(timedelta(hours=8), 'CST')

FIELDS = ('appName', 'appId', 'instanceId', 'traceId', 'className', 'methodName',
          'opKey', 'opMethod', 'formId', 'formName', 'userID', 'userName',
          'tenantId', 'accountId', 'datasource', 'level', 'time', 'keyword', 'slowQuery', 'size', 'ip')
LOG_FIELDS = (('traceId', 'trace_id'), ('appName', 'service'), ('instanceId', 'instance_id'),
              ('tenantId', 'tenant_id'), ('appId', 'app_id'), ('className', 'class_name'),
              ('methodName', 'method_name'), ('opKey', 'op_key'), ('opMethod', 'op_method'),
              ('formId', 'form_id'), ('formName', 'form_name'), ('userID', 'user_id'),
              ('userName', 'user_name'), ('accountId', 'account_id'), ('ip', 'ip'),
              ('level', 'level'), ('keyword', 'keyword'))
COOKIE_ATTRIBUTES = ('version', 'name', 'value', 'port', 'port_specified', 'domain',
                     'domain_specified', 'domain_initial_dot', 'path', 'path_specified',
                     'secure', 'expires', 'discard', 'comment', 'comment_url', 'rfc2109')
AUTH_CODES = (401, 403, 50009)

class MonitorError(Exception):
    pass

class AuthError(MonitorError):
    pass

class NetworkError(MonitorError):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise AuthError('服务返回重定向，登录状态可能已失效。')

class Client:
    def __init__(self, base):
        self.base = base
        self.csrf = None
        self.reset()

    def reset(self):
        self.jar = http.cookiejar.CookieJar()
        self.http = urllib.request.build_opener(NoRedirect(), BusinessHTTPS(), urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, path, data=None, method='POST'):
        headers = {'Accept': 'application/json'}
        payload = None
        if method == 'POST':
            if path == 'getPublicKey':
                headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'
                payload = urllib.parse.urlencode(data or {}).encode()
            else:
                headers['Content-Type'] = 'application/json'
                payload = json.dumps(data or {}).encode()
        if self.csrf:
            headers['monitor-csrf-token'] = self.csrf
        req = urllib.request.Request(self.base + path, data=payload, headers=headers, method=method)
        try:
            with self.http.open(req, timeout=25) as response:
                body = response.read(8_000_001)
                if len(body) > 8_000_000:
                    raise MonitorError('响应超出大小限制。')
                token = response.headers.get('monitor-csrf-token')
                result = json.loads(body)
        except (urllib.error.URLError, TimeoutError, OSError):
            raise NetworkError('网络请求失败或超时。') from None
        except ValueError:
            raise NetworkError('响应格式异常。') from None
        if token:
            self.csrf = token
        return result

    def checked(self, path, data=None, method='POST'):
        result = self.request(path, data, method)
        if not isinstance(result, dict):
            raise MonitorError('Monitor 返回结构异常；已停止。')
        if result.get('code') != 0:
            if result.get('code') in AUTH_CODES:
                raise AuthError('登录状态已失效。')
            raise MonitorError('Monitor 返回权限或业务错误；已停止。')
        return result.get('data')

    def settings(self):
        data = self.checked('queryLogDatasource')
        if not isinstance(data, dict) or 'logKeywordEncryptEnable' not in data or 'datasource' not in data:
            raise MonitorError('日志数据源配置结构不受支持。')
        return data

    def query(self, options, start, end, settings):
        body = dict.fromkeys(FIELDS, '')
        body.update({key: getattr(options, attr) for key, attr in LOG_FIELDS if getattr(options, attr)})
        body.update(slowQuery=bool(options.slow_query), size=options.limit, time=[iso(start), iso(end)])
        if settings['datasource']:
            body['datasource'] = settings.get('default') or ''
            if not body['datasource']:
                raise MonitorError('无法确定默认日志数据源。')
        if settings['logKeywordEncryptEnable'] and body['keyword']:
            body['keyword'] = base64.b64encode(body['keyword'].encode()).decode()
        result = self.checked('logQuery', body)
        if not isinstance(result, list) or not all(isinstance(x, dict) for x in result):
            raise MonitorError('日志响应结构不受支持；已停止。')
        return result

    def events(self, options, start, end):
        # 与前端一致：参数先逐项编码，再由请求层编码一次。
        params = {'startDate': local_time(start), 'endDate': local_time(end), 'size': options.limit,
                  'firstEventType': options.event_type or '', 'secondEventType': options.event_name or '',
                  'clusterName': '', 'appName': options.service or '', 'appId': options.app_id or '',
                  'instanceId': options.instance_id or '', 'ip': options.ip or '',
                  'traceId': options.trace_id or '', 'tenantId': options.tenant_id or '',
                  'accountId': options.account_id or '', 'userId': options.user_id or '',
                  'userName': options.user_name or '', 'keyword': options.keyword or ''}
        encoded = {k: urllib.parse.quote(str(v), safe='') for k, v in params.items()}
        data = self.checked('eventdata?' + urllib.parse.urlencode(encoded), method='GET')
        if not isinstance(data, dict) or not isinstance(data.get('eventDataList'), list):
            raise MonitorError('事件日志响应结构不受支持；已停止。')
        return data

def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')

def local_time(value):
    return value.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S')

def project_root():
    root = os.environ.get('KINGDEE_PROJECT_ROOT')
    if root:
        return Path(root).expanduser().resolve()
    cwd = Path.cwd()
    return next((p for p in (cwd, *cwd.parents) if (p / 'monitor-tools' / 'config').is_dir()), cwd)


def ocr_interpreter():
    override = os.environ.get('MONITOR_OCR_PYTHON')
    if override:
        return override if Path(override).exists() else None
    venv = project_root() / 'monitor-tools' / '.venv'
    for candidate in (venv / 'bin/python', venv / 'Scripts/python.exe'):
        if candidate.exists():
            return str(candidate)
    return None

def ocr_candidate(image_path):
    interpreter = ocr_interpreter()
    if not interpreter:
        return None
    helper = Path(__file__).with_name('monitor-captcha-ocr.py')
    try:
        result = subprocess.run([interpreter, str(helper), str(image_path)],
                                capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    answer = result.stdout.strip()
    return answer if result.returncode == 0 and re.fullmatch(r'[A-Za-z0-9]{4}', answer) else None

def reveal(path):
    try:
        if os.name == 'nt':
            os.startfile(path)
        else:
            subprocess.run(['open', path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        print(f'无法自动打开验证码图片，请手动打开：{path}', file=sys.stderr)

def solve_captcha(image, mode, attempt, attempts, interactive):
    if mode == 'auto' and not (interactive and attempt == attempts):
        candidate = ocr_candidate(image)
        if candidate:
            print(f'验证码 OCR（第 {attempt}/{attempts} 次）：{candidate}', file=sys.stderr)
            return candidate
        if not interactive:
            return None
        print('OCR 未识别出可用结果，请人工输入。', file=sys.stderr)
    elif not interactive:
        raise MonitorError('人工验证码需要交互终端；请改用 --captcha auto。')
    reveal(image)
    answer = input('请输入已打开图片中的验证码：').strip()
    return answer if re.fullmatch(r'[A-Za-z0-9]{1,16}', answer) else None

def sweep_stale(prefix='monitor-captcha-', age=86400):
    for path in Path(tempfile.gettempdir()).glob(prefix + '*'):
        try:
            if time.time() - path.stat().st_mtime > age:
                path.unlink()
        except OSError:
            pass

def login(client, username, password, mode, attempts, interactive):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    if mode == 'auto' and not ocr_interpreter() and not interactive:
        raise MonitorError('未找到 OCR 解释器且当前不是交互终端；请配置 MONITOR_OCR_PYTHON 或用 --captcha manual 登录一次。')
    sweep_stale()
    for attempt in range(1, attempts + 1):
        key = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
        challenge = client.request('verifyCode', {'key': key})
        data = challenge.get('data') if isinstance(challenge, dict) and challenge.get('code') == 0 else None
        if not isinstance(data, dict) or not data.get('loginId'):
            raise MonitorError('验证码响应结构不受支持。')
        answer = ''
        if data.get('enable'):
            match = re.fullmatch(r'data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=]+)', data.get('code') or '')
            if not match:
                raise MonitorError('验证码图片格式不受支持。')
            fd, name = tempfile.mkstemp(prefix='monitor-captcha-', suffix='.jpg')
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(base64.b64decode(match.group(1), validate=True))
                answer = solve_captcha(Path(name), mode, attempt, attempts, interactive)
            finally:
                try:
                    Path(name).unlink(missing_ok=True)
                except OSError:
                    pass
            if not answer:
                print(f'未识别出 4 位验证码，换图重试（{attempt}/{attempts}）。', file=sys.stderr)
                continue
        # 前端在获取公钥之前写入验证码 Cookie，部分环境会在此步骤校验验证码。
        if answer:
            host = urllib.parse.urlsplit(client.base).hostname
            client.jar.set_cookie(http.cookiejar.Cookie(0, 'verifyCode', answer, None, False, host, False,
                                                        False, '/', True, False, None, True, None, None, {}, False))
        public = client.checked('getPublicKey', {'userName': username})
        if not isinstance(public, dict) or not public.get('publicKey'):
            raise MonitorError('登录公钥响应结构不受支持。')
        pem = ('-----BEGIN PUBLIC KEY-----\n' + public['publicKey'] + '\n-----END PUBLIC KEY-----').encode()
        keyobj = serialization.load_pem_public_key(pem)
        encrypted = keyobj.encrypt(password.encode(), padding.OAEP(mgf=padding.MGF1(hashes.SHA1()),
                                                                   algorithm=hashes.SHA1(), label=None))
        result = client.request('login', {'username': username.strip(),
                                          'password': base64.b64encode(encrypted).decode(),
                                          'key': '', 'loginId': data['loginId']})
        if isinstance(result, dict) and result.get('code') == 0:
            if not client.csrf:
                raise MonitorError('登录响应缺少 CSRF 信息，已停止。')
            return
        message = str(result.get('msg') or '') if isinstance(result, dict) else ''
        if '验证码' in message:
            print(f'验证码未被接受，重试（{attempt}/{attempts}）。', file=sys.stderr)
            continue
        raise MonitorError('登录失败：' + (re.sub(r'\s+', ' ', message)[:40] or '返回结构异常') + '；已停止。')
    raise MonitorError(f'自动登录失败 {attempts} 次；请用 --captcha manual 成功登录一次以缓存会话。')

def private_file(path, label):
    if os.name != 'posix':
        return  # Windows 无 POSIX 权限位，依赖用户目录 ACL
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise MonitorError(f'{label}必须由当前用户拥有，权限应为 600。')

def configuration(path):
    private_file(path, '配置文件')
    with path.open(encoding='utf-8') as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data[k]
                                             for k in ('base_url', 'username', 'password')):
        raise MonitorError('Monitor 配置缺少必要字段。')
    return data

def save_session(client, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({'csrf': client.csrf, 'cookies': [
        {name: getattr(cookie, name) for name in COOKIE_ATTRIBUTES} for cookie in client.jar]})
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.monitor-session-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(payload)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise

def restore_session(client, path):
    private_file(path, '会话缓存')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data.get('csrf'), str) or not data['csrf']:
            return None
        for item in data.get('cookies') or []:
            cookie = http.cookiejar.Cookie(rest={}, **{name: item[name] for name in COOKIE_ATTRIBUTES})
            if cookie.is_expired():
                return None
            client.jar.set_cookie(cookie)
        client.csrf = data['csrf']
    except (OSError, KeyError, TypeError, ValueError):
        return None
    try:
        return client.settings()
    except MonitorError:
        client.reset()
        return None

def acquire_session(client, config, args, session_path):
    if session_path and session_path.exists():
        settings = restore_session(client, session_path)
        if settings is not None:
            save_session(client, session_path)
            print('已复用登录会话。', file=sys.stderr)
            return settings
    client.reset()
    login(client, config['username'], config['password'], args.captcha, args.login_attempts, sys.stdin.isatty())
    settings = client.settings()
    if session_path:
        save_session(client, session_path)
    print('登录成功。', file=sys.stderr)
    return settings
