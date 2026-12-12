"""Use private temporary session files and no external requests."""
from pathlib import Path
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cosmic_login as cli
import platform_session as ps


ORIGIN = "https://cosmic.example.invalid/ierp"
DC = "12"
IDENTITY = {"accountId": DC, "userId": "101", "formId": "pc_main_console", "pageId": "p1"}


def response(body, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(body).encode()
    result.headers.update({"content-type": "application/json", "kd-csrf-token": "synthetic"})
    return result


class LoginBoundaries(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.context = contextlib.ExitStack()
        self.addCleanup(self.context.close)
        self.context.enter_context(patch.dict(os.environ, {"KINGDEE_CLI_SESSION_DIR": private.name}))
        self.send = self.context.enter_context(patch.object(requests.adapters.HTTPAdapter, "send",
                                                            side_effect=AssertionError("no network")))
        self.path = ps.cache_path(ps.session_target(ORIGIN), DC, "fixture")

    def client(self):
        session = requests.Session()
        session.cookies.set("sid", "local", domain="cosmic.example.invalid", path="/")
        self.addCleanup(session.close)
        return session

    def test_cli_dash_defers_password_until_after_failed_reuse(self):
        current = ps.FormSession(self.client(), ORIGIN, DC)
        current.user_id = "101"
        current.csrf = "synthetic"
        original = os.environ.get
        def forbid_secret(name, default=None):
            if name == "KINGDEE_CLI_PASSWORD":
                self.fail("password read before verified reuse")
            return original(name, default)
        with patch.object(sys, "argv", ["cosmic_login.py", ORIGIN, "fixture", "-", DC]), \
                patch.object(ps, "reuse", return_value=current), patch.object(os.environ, "get", side_effect=forbid_secret), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            cli.main()
        self.assertIn("SESSION_REUSED=True", output.getvalue())

    def test_expired_cache_cannot_rebind_identity(self):
        ps.save_session(self.path, self.client(), "101")
        before = self.path.read_bytes()
        self.send.side_effect = [response({}, 401), response(dict(IDENTITY, userId="202"))]
        provider = Mock(return_value="fake")
        with patch.object(ps, "login", return_value=self.client()) as login, self.assertRaises(ValueError):
            ps.acquire(ORIGIN, DC, "fixture", provider)
        self.assertEqual(self.path.read_bytes(), before)
        provider.assert_called_once()
        login.assert_called_once()
        self.assertEqual(self.send.call_count, 2)

    def test_validated_rotation_is_available_to_browser_handoff(self):
        ps.save_session(self.path, self.client(), "101")
        def rotate(client, *args, **kw):
            client.cookies.set("sid", "rotated", domain="cosmic.example.invalid", path="/")
            return response(IDENTITY)
        with patch.object(requests.Session, "post", new=rotate):
            ps.reuse(ORIGIN, DC, "fixture").session.close()
        session, user_id = ps.load_session(self.path)
        with session:
            self.assertEqual((session.cookies.get("sid"), user_id), ("rotated", "101"))

    def test_denied_rotation_cannot_replace_verified_cache(self):
        ps.save_session(self.path, self.client(), "101")
        before = self.path.read_bytes()
        def rotate(client, *args, **kw):
            client.cookies.clear()
            return response({}, 403)
        with patch.object(requests.Session, "post", new=rotate), self.assertRaises(requests.HTTPError):
            ps.reuse(ORIGIN, DC, "fixture")
        self.assertEqual(self.path.read_bytes(), before)

    def test_verified_cache_rejects_missing_cookie(self):
        self.send.side_effect = [response(IDENTITY)]
        with self.assertRaises(ValueError):
            ps.cache_verified(ORIGIN, DC, "fixture", requests.Session())
        self.assertFalse(self.path.exists())

    def test_probe_rejects_explicit_failure_even_with_user_id(self):
        for body in [dict(userId="x", success=False), dict(userId="x", loginStatus=False),
                     dict(userId="x", errorCode="403")]:
            with self.subTest(body=body), patch.object(cli.requests, "post", return_value=response(body)):
                self.assertFalse(cli.check_session(ORIGIN, "sid=synthetic"))

    def test_malformed_datacenter_never_becomes_a_login(self):
        for value in [{"success": False, "message": "not a list"}, {"data": [{"id": None}]}, ["not a DC"]]:
            with self.subTest(shape=type(value).__name__), patch.object(cli.requests, "get", return_value=response(value)), \
                    patch.object(cli, "login", return_value={"success": True}) as login:
                result = cli.auto_login(ORIGIN, "fixture", "fake")
                self.assertFalse(result["success"])
                login.assert_not_called()

    def test_form_action_failure_never_replays_or_leaves_a_live_signature(self):
        for problem in [requests.Timeout("offline"), response({}, 401), response([], 302), response({})]:
            with self.subTest(kind=type(problem).__name__):
                form = ps.FormSession(self.client(), ORIGIN, DC)
                self.send.reset_mock()
                self.send.side_effect = [response(IDENTITY), problem]
                form.open({"formId": "pc_main_console"})
                with self.assertRaises((ValueError, requests.RequestException)):
                    form.action("p1", "bar", "submit")
                self.assertIsNone(form.csrf)
                with self.assertRaises(ValueError):
                    form.action("p1", "bar", "submit")
                self.assertEqual(self.send.call_count, 2)

    def test_upstream_error_text_is_not_cli_diagnostics(self):
        for body in [{"success": False, "description": "do-not-echo"}, {"publicKey": "do-not-echo"}]:
            with self.subTest(kind=next(iter(body))), patch.object(requests.Session, "post", return_value=response(body)):
                result = cli.login(ORIGIN, "fixture", "fake", DC)
                self.assertFalse(result["success"])
                self.assertNotIn("do-not-echo", str(result["error"]))

    def test_shared_login_closes_session_on_first_error(self):
        client = Mock()
        client.post.side_effect = requests.Timeout("offline")
        with patch.object(ps.requests, "Session", return_value=client), self.assertRaises(requests.Timeout):
            ps.login(ORIGIN, DC, "fixture", "fake")
        client.close.assert_called_once()
        client.post.assert_called_once()

    def test_password_login_closes_only_self_owned_sessions(self):
        client = Mock()
        client.post.side_effect = requests.Timeout("offline")
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(side_effect=lambda *a: client.close())
        with patch.object(cli.requests, "Session", return_value=client):
            self.assertFalse(cli.login(ORIGIN, "fixture", "fake", DC)["success"])
        client.close.assert_called_once()
        client.close.reset_mock()
        self.assertFalse(cli.login(ORIGIN, "fixture", "fake", DC, session=client)["success"])
        client.close.assert_not_called()

    def test_stale_rotation_does_not_clobber_more_recent_cookie(self):
        ps.save_session(self.path, self.client(), "101")
        def other_writer(client, *args, **kw):
            other = self.client()
            other.cookies.set("sid", "new", domain="cosmic.example.invalid", path="/")
            ps.save_session(self.path, other, "101")
            client.cookies.set("sid", "stale", domain="cosmic.example.invalid", path="/")
            return response(IDENTITY)
        with patch.object(requests.Session, "post", new=other_writer), self.assertRaises(ValueError):
            ps.reuse(ORIGIN, DC, "fixture")
        cached, uid = ps.load_session(self.path)
        with cached:
            self.assertEqual((uid, cached.cookies.get("sid")), ("101", "new"))

    def test_invalid_session_directory_blocks_before_password_or_request(self):
        if os.name != "posix":
            self.skipTest("POSIX permission check")
        self.path.parent.chmod(0o755)
        password = Mock(return_value="fake")
        with self.assertRaises(ValueError):
            ps.acquire(ORIGIN, DC, "fixture", password)
        self.send.assert_not_called()
        password.assert_not_called()

    def test_login_uses_same_default_deployment_as_console(self):
        with patch.object(cli, "login", return_value={"success": False}) as login:
            cli.auto_login("https://cosmic.example.invalid", "fixture", "fake", DC, reuse_cli_session=True)
        self.assertEqual(login.call_args.args[0], ORIGIN)

    def test_rejected_config_with_identity_fields_never_renews_or_reuses(self):
        ps.save_session(self.path, self.client(), "101")
        password = Mock(return_value="fake")
        self.send.side_effect = [response(dict(IDENTITY, error_code="403"))]
        with self.assertRaises(ValueError):
            ps.acquire(ORIGIN, DC, "fixture", password)
        self.assertEqual(self.send.call_count, 1)
        password.assert_not_called()

    def test_no_session_probe_is_sent_when_dash_has_no_cookie(self):
        with patch.dict(os.environ, {"KINGDEE_CLI_COOKIE": ""}), \
                patch.object(sys, "argv", ["cosmic_login.py", "--check", ORIGIN, "-"]), \
                contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as stop:
            cli.main()
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(out.getvalue(), "SESSION_VALID=False\n")
        self.send.assert_not_called()
