"""Exercise the installed clients with an ephemeral loopback HTTPS service. No business traffic."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import runpy
import ssl
import socket
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit


class Echo(BaseHTTPRequestHandler):
    def do_GET(self):
        self.rfile.read(int(self.headers.get('Content-Length', '0')))
        data = [{'id': 'sample'}] if 'getAllDatacenters' in self.path else {'ok': True}
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    do_POST = do_GET

    def log_message(self, *args):
        pass


def client(name, root):
    if name == 'testing':
        root = root / 'runtime/kingdee-platform'
        name = 'platform'
    folder = root if name == 'cosmic-login' else root / 'scripts'
    if name == 'platform':
        folder /= 'kingdee_dev'
    sys.path.insert(0, str(folder))
    import kingdee_tls as tls
    assert Path(tls.__file__).resolve().parent == folder
    for address, private in [('10.0.0.1', True), ('172.16.0.1', True), ('172.31.255.254', True),
                             ('192.168.1.2', True), ('127.0.0.1', True), ('::1', True),
                             ('fd00::4', True), ('::ffff:10.1.2.3', True), ('172.32.0.1', False),
                             ('8.8.8.8', False), ('0.0.0.0', False), ('2001:db8::2', False),
                             ('unresolved', False)]:
        assert tls.private_peer(SimpleNamespace(getpeername=lambda: (address, 443))) == private
    assert tls.flag(None) is None and tls.flag('  ') is None
    assert tls.flag('false') is False and tls.flag('true') is True
    try:
        tls.flag('typo')
    except ValueError:
        pass
    else:
        raise AssertionError('invalid TLS value accepted')
    assert type(tls.tls_context(proxy=True)) is ssl.SSLContext
    if name == 'cosmic':
        from route_client import RouteClient
        form = runpy.run_path(str(folder/'cosmic-form-metadata.py'))['FormMetadata']
        base = runpy.run_path(str(folder/'cosmic-basedata-query.py'))['BaseDataQuery']
        def query(url, **flags):
            section = dict(apiUrl=url, **flags)
            config = dict(graph={'dbPath': ':memory:'}, meta=section, basedata=section)
            for post in (RouteClient(section).post, form(config)._post, base(config)._post):
                assert post({}) == {'ok': True}
            return True
        for value, expected in [(False, False), ('false', False), (True, True), ('true', True),
                                (None, None), ('', None)]:
            section = dict(skipSslVerify=value)
            cfg = dict(graph={'dbPath': ':memory:'}, meta=section)
            assert RouteClient(section).skip_ssl_verify is expected
            assert form(cfg).skip_ssl_verify is expected
            assert base(cfg).skip_ssl_verify is expected
        assert base(dict(graph={'dbPath': ':memory:'}, meta={'skipSslVerify': True},
                         basedata={'skipSslVerify': False})).skip_ssl_verify is False
        return query
    if name == 'cosmic-login':
        import cosmic_login
        return lambda url: cosmic_login.list_datacenters(url) == [{'id': 'sample'}]
    if name == 'platform':
        import requests
        from openapi import business_session
        def fields(url):
            with business_session(requests.Session()) as session:
                return session.get(url, timeout=5).json()['ok']
        return fields
    if name == 'kcs-ops':
        import kcs_ops
        def inspect(url):
            with kcs_ops.kcs_opener().open(url, timeout=5) as response:
                return json.load(response)['ok']
        return inspect
    if name == 'openapi-client':
        from kingdee_openapi import request
        return lambda url: request(urlsplit(url), 'GET', '/example', None, {}, timeout=5, insecure=False)[0] == 200
    if name == 'observability':
        import monitor_client
        return lambda url: monitor_client.Client(url).request('/read', method='GET')['ok']
    raise AssertionError(name)


def direct_http(root, url, ca):
    # Check the real HTTP entry separately from the bundled platform session.
    cmd = [sys.executable, '-B', str(root / 'scripts/run_dev_probe.py'), '--mode', 'local',
           '--scope-id', 'loopback-fixture', '--target-alias', 'echo', '--expected-evidence', 'echo']
    for setting, expected, address in [
            ({}, 200, url),
            ({'KINGDEE_ENV': 'prod', 'KINGDEE_TLS_VERIFY': ''}, 200, url),
            ({'KINGDEE_TLS_VERIFY': '1'}, 'SSLCertVerificationError', url),
            ({'KINGDEE_CA_FILE': str(ca)}, 200, url),
            ({'KINGDEE_CA_FILE': str(ca)}, 'SSLCertVerificationError', url.replace('127.0.0.1', 'localhost'))]:
        proc = subprocess.run([*cmd, '--url', address], env={**os.environ, **setting},
                              timeout=20, capture_output=True, text=True)
        response = json.loads(proc.stdout)['response']
        assert proc.returncode == int(expected != 200)
        assert response.get('status', response.get('error')) == expected
    print('direct HTTP TLS verified', flush=True)


def check(name, root, directory):
    ca = directory / 'ca.pem'
    key = directory / 'server.key'
    cfg = directory / 'tls.cnf'
    cfg.write_text('[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=v3\n[dn]\n'
                   'CN=server.example.invalid\n[v3]\nsubjectAltName=IP:127.0.0.1\n'
                   'basicConstraints=critical,CA:TRUE\n', encoding='ascii')
    subprocess.run(['openssl', 'req', '-new', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '1',
                    '-config', cfg.name, '-out', ca.name, '-keyout', key.name], check=True, cwd=directory,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(ca, key)
    call = client(name, root)
    with ThreadingHTTPServer(('127.0.0.1', 0), Echo) as http:
        http.socket = server.wrap_socket(http.socket, server_side=True)
        thread = threading.Thread(target=http.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        url = 'https://127.0.0.1:' + str(http.server_port)
        def rejected(target, **flags):
            try:
                call(target, **flags)
            except Exception as exc:
                # Monitor intentionally redacts transport exceptions.
                assert 'CERTIFICATE_VERIFY_FAILED' in str(exc) or type(exc).__name__ == 'NetworkError', repr(exc)
            else:
                raise AssertionError('untrusted or mismatched server accepted')
        try:
            if name == 'testing':
                direct_http(root, url, ca)
            for env in ('dev', 'prod', 'custom'):
                with patch.dict(os.environ, KINGDEE_ENV=env, KINGDEE_TLS_VERIFY=''):
                    assert call(url)
            # The service remains on loopback. Simulate only the public peer result.
            with patch.object(socket.socket, 'getpeername', return_value=('203.0.113.2', 443)):
                rejected(url)
            if name == 'cosmic':
                assert call(url, skipSslVerify=None) and call(url, skipSslVerify='')
                rejected(url, skipSslVerify=False)
                rejected(url, skipSslVerify='false')
            with patch.dict(os.environ, KINGDEE_TLS_VERIFY='true'):
                rejected(url)
            with patch.dict(os.environ, KINGDEE_CA_FILE=str(ca)):
                assert call(url)
                rejected(url.replace('127.0.0.1', 'localhost'))
            if name == 'kcs-ops':
                with patch.dict(os.environ, SSL_CERT_FILE=str(ca)):
                    assert call(url)
                    rejected(url.replace('127.0.0.1', 'localhost'))
            assert ssl.create_default_context().check_hostname
        finally:
            http.shutdown()
            thread.join()


if __name__ == '__main__':
    os.environ['NO_PROXY'] = '*'
    with tempfile.TemporaryDirectory() as temp:
        check(sys.argv[1].removeprefix('kingdee-'), Path(sys.argv[2]).resolve(), Path(temp))
