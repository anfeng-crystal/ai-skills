"""Offline tests: actual CLI/FormSession/cache, only HTTP and fresh auth fixture mocked."""
import contextlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cosmic_login as cli
import platform_session as ps

DEV_SCRIPTS = Path(__file__).resolve().parents[2] / "kingdee-platform" / "scripts" / "kingdee_dev"
if (DEV_SCRIPTS / "platform_auth.py").is_file():
    sys.path.insert(0, str(DEV_SCRIPTS))
    import platform_auth
else:
    platform_auth = None


ORIGIN = "https://dev.example.invalid/ierp"
OTHER = "https://other-dev.example.invalid/ierp"
DC = "12"
USER = "fixture-alice"
UID = "101"
CONSOLE = {"formId": "pc_main_console"}


def form(**fields):
    return {"accountId": DC, "userId": UID, "formId": CONSOLE["formId"], "pageId": "offline-page"} | fields


class SharedSessionRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"KINGDEE_CLI_SESSION_DIR": self.tmp.name, "KINGDEE_CLI_PASSWORD": "",
            "KINGDEE_LOGIN_SKILL": str(Path(ps.__file__).parent), "KINGDEE_DEV_USERNAME": USER,
            "KINGDEE_DEV_PASSWORD": "", "KINGDEE_DEV_ALLOW_SESSION_TAKEOVER": "0"})
        env.start()
        self.addCleanup(env.stop)
        if platform_auth is not None:
            platform_auth.session_module.cache_clear()
            self.addCleanup(platform_auth.session_module.cache_clear)
        self.replies = []
        self.requests = []
        transport = patch.object(requests.adapters.HTTPAdapter, "send", side_effect=self.respond)
        transport.start()
        self.addCleanup(transport.stop)
        self.provider = Mock(return_value="offline-placeholder")
        fresh_auth = patch.object(ps, "login", side_effect=lambda *a, **k: self.client())
        self.login = fresh_auth.start()
        self.addCleanup(fresh_auth.stop)
        self.addCleanup(self.assertEqual, self.replies, [])

    def respond(self, request, **kwargs):
        self.requests.append(request)
        self.assertTrue(request.url.endswith(("/form/getConfig.do", "/api/login/getUserLanguage.do")), request.url)
        if not self.replies:
            self.fail("unexpected HTTP request (no network performed)")
        fixture = self.replies.pop(0)
        if isinstance(fixture, Exception):
            raise fixture
        code, body, csrf = fixture
        response = requests.Response()
        response.status_code, response.url, response.request = code, request.url, request
        response._content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        response.encoding = "utf-8"
        if csrf:
            response.headers["kd-csrf-token"] = "fixture-csrf"
        if code == 302:
            response.headers["Location"] = "/login"
        return response

    def queue(self, code=200, body=None, csrf=True):
        self.replies.append((code, form() if body is None else body, csrf))

    def client(self, token="fixture-alice-cookie"):
        session = requests.Session()
        self.addCleanup(session.close)
        session.cookies.set("sid", token, domain="dev.example.invalid", path="/")
        return session

    def path(self, origin=ORIGIN, account=DC, name=USER):
        return ps.cache_path(ps.session_target(origin), account, name)

    def seed(self, origin=ORIGIN, account=DC, name=USER, uid=UID):
        self.queue(body=form(userId=uid, accountId=account))
        ps.cache_verified(origin, account, name, self.client(token=f"{name}-cookie"))
        return self.path(origin, account, name)

    def acquire(self, origin=ORIGIN, account=DC, name=USER):
        return ps.acquire(origin, account, name, self.provider)

    def no_login(self):
        self.provider.assert_not_called()
        self.login.assert_not_called()

    def test_verified_previous_store_migrates_once_without_relogin(self):
        home = Path(self.tmp.name)
        repo = home / "repo"
        (repo / ".git").mkdir(parents=True)
        local = repo / "skills/kingdee/kingdee-cosmic-login"
        with patch.object(ps, "SKILL_ROOT", local), patch.dict(os.environ, {
                "KINGDEE_CLI_SESSION_DIR": "", "XDG_CACHE_HOME": str(home), "LOCALAPPDATA": str(home)}):
            path = self.path()
            self.assertEqual(path.parent, home / "kingdee-dev/sessions")
            old = repo / ".kingdee-cli-sessions" / path.name
            ps.save_session(old, self.client(), UID)
            self.queue(body=form(userId="wrong"))
            with self.assertRaisesRegex(ValueError, "身份"):
                self.acquire()
            self.assertFalse(path.exists())
            with patch.dict(os.environ, KINGDEE_CLI_SESSION_DIR=str(home / "explicit")):
                self.assertIsNone(ps.reuse(ORIGIN, DC, USER))
            self.queue()
            self.acquire().session.close()
            self.assertTrue(old.is_file())
            self.assertEqual(ps._read_entry(path)["user_id"], UID)
            self.assertEqual(ps.existing_path(path), path)
            self.no_login()

    def test_same_user_and_site_reuse(self):
        self.seed()
        self.queue(body=form(userId=int(UID)))
        self.assertEqual(self.acquire("https://dev.example.invalid").user_id, UID)
        self.assertIn("sid=fixture-alice-cookie", self.requests[-1].headers["Cookie"])
        self.no_login()

    def test_same_dc_different_user_cannot_reuse(self):
        self.seed()
        self.queue(body=form(userId="202"))
        with self.assertRaises(ValueError):
            self.acquire()
        self.no_login()

    def test_cli_does_not_report_other_user_as_reused(self):
        self.seed()
        self.queue(body=form(userId="202"))
        stdout = io.StringIO()
        code = 0
        with patch.object(sys, "argv", ["cosmic_login.py", ORIGIN, USER, "-", DC]), contextlib.redirect_stdout(stdout):
            try:
                cli.main()
            except SystemExit as stopped:
                code = stopped.code
        self.assertEqual(code, 1, stdout.getvalue())
        self.assertIn("LOGIN_FAILED", stdout.getvalue())
        self.assertNotIn("fixture-csrf", stdout.getvalue())
        self.no_login()

    def browser_handoff(self, user=UID):
        self.queue(body=form(userId=user))
        before = len(self.requests)
        handoff = platform_auth.browser_session_cache(ORIGIN, DC)
        self.assertEqual(len(self.requests), before + 1)
        self.assertTrue(self.requests[-1].url.endswith("/form/getConfig.do"))
        return handoff

    @unittest.skipUnless(platform_auth, "kingdee-platform companion skill required")
    def test_owner_lookup_never_logs_in_or_contacts_the_platform(self):
        self.assertIsNone(platform_auth.known_browser_user(ORIGIN, DC))
        self.seed()
        before = len(self.requests)
        self.assertEqual(platform_auth.known_browser_user(ORIGIN, DC), UID)
        self.assertIsNone(platform_auth.known_browser_user(OTHER, DC))
        self.assertIsNone(platform_auth.known_browser_user(ORIGIN, "13"))
        self.assertEqual(len(self.requests), before)
        self.no_login()

    @unittest.skipUnless(platform_auth, "kingdee-platform companion skill required")
    def test_browser_handoff_rejects_changed_console_identity(self):
        self.seed()
        with self.assertRaises(ValueError):
            self.browser_handoff("202")

    def run_browser(self, handoff):
        source = (DEV_SCRIPTS / "browser_session.mjs").read_text(encoding="utf-8")
        input_data = json.dumps({"origin": ORIGIN, "account": DC, "browserSession": handoff})
        script = source + """
const input = INPUT_DATA;
let installedUser;
let target;
globalThis.fetch = async (url, options) => {
  if (url !== "/ierp/form/getConfig.do" || options.method !== "POST" ||
      JSON.parse(options.body.get("params")).formId !== "pc_main_console") throw new Error("unexpected request");
  return { ok: !!installedUser, status: installedUser ? 200 : 401, type: "basic",
    headers: { get: key => key === "kd-csrf-token" && installedUser ? "fixture" : null },
    text: async () => JSON.stringify({ accountId: "12", userId: installedUser,
                                      formId: "pc_main_console", pageId: "fixture" }) };
};
const page = {
  async goto(url) { target = url; },
  async url() { return target; },
  async evaluate(fn, timeout) { return fn(timeout); },
  async cdp(method, opts) {
    if (method !== "Network.setCookies" || opts.cookies.length !== 1) throw new Error("bad fixture handoff");
    installedUser = { "fixture-alice-cookie": "101", "fixture-bob-cookie": "202" }[opts.cookies[0].value];
    if (!installedUser) throw new Error("unknown fixture cookie");
  }
};
try {
  await openAuthenticatedBrowserPage(page, input.origin, 200);
  console.log(JSON.stringify({ accepted: true, injected: !!installedUser }));
} catch {
  console.log(JSON.stringify({ accepted: false, injected: !!installedUser }));
}
""".replace("INPUT_DATA", input_data)
        result = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    @unittest.skipUnless(platform_auth and shutil.which("node"), "kingdee-platform companion and Node required")
    def test_python_browser_handoff_reads_same_verified_cache(self):
        self.seed()
        handoff = self.browser_handoff()
        self.assertEqual(self.run_browser(handoff), {"accepted": True, "injected": True})

    @unittest.skipUnless(platform_auth and shutil.which("node"), "kingdee-platform companion and Node required")
    def test_replaced_cache_after_handoff_is_rejected_before_cookie_injection(self):
        other = self.seed(name="fixture-bob", uid="202")
        dest = self.seed()
        handoff = self.browser_handoff()
        dest.write_bytes(other.read_bytes())
        self.assertEqual(self.run_browser(handoff), {"accepted": False, "injected": False})

    def test_wrong_datacenter_no_login(self):
        self.seed()
        self.queue(body=form(accountId="13"))
        with self.assertRaises(ValueError):
            self.acquire()
        self.no_login()

    def test_environment_username_and_datacenter_keys_are_separate(self):
        self.seed()
        for origin, dc, user in [(OTHER, DC, USER), (ORIGIN, "13", USER),
                                 (ORIGIN, DC, "fixture-bob"),
                                 ("https://dev.example.invalid/alternate", DC, USER)]:
            with self.subTest(origin=origin, dc=dc, user=user):
                self.assertIsNone(ps.reuse(origin, dc, user))
        self.assertEqual(len(self.requests), 1)
        self.no_login()

    def test_misplaced_whole_cache_is_rejected_before_request(self):
        source = self.seed(name="fixture-bob", uid="202")
        dest = self.path()
        dest.write_bytes(source.read_bytes())
        dest.chmod(0o600)
        with self.assertRaises(ValueError):
            ps.reuse(ORIGIN, DC, USER)
        self.assertEqual(len(self.requests), 1)
        self.no_login()

    def test_cache_from_other_environment_is_rejected_before_request(self):
        source = self.seed(OTHER)
        dest = self.path()
        dest.write_bytes(source.read_bytes())
        dest.chmod(0o600)
        with self.assertRaises(ValueError):
            ps.reuse(ORIGIN, DC, USER)
        self.assertEqual(len(self.requests), 1)
        self.no_login()

    def test_bad_json_file_is_not_expiry(self):
        cache = self.seed()
        cache.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.acquire()
        self.assertEqual(len(self.requests), 1)
        self.no_login()

    @unittest.skipUnless(os.name == "posix", "POSIX permission test")
    def test_insecure_file_is_not_expiry(self):
        self.seed().chmod(0o644)
        with self.assertRaises(ValueError):
            self.acquire()
        self.assertEqual(len(self.requests), 1)
        self.no_login()

    def test_legacy_unbound_cookie_list_cannot_reuse(self):
        dest = self.path()
        legacy = '[{"name":"sid","value":"unbound"}]'
        dest.write_text(legacy, encoding="utf-8")
        dest.chmod(0o600)
        self.assertIsNone(ps.reuse(ORIGIN, DC, USER))
        self.assertEqual(dest.read_text(encoding="utf-8"), legacy)
        self.assertEqual(len(self.requests), 0)
        self.no_login()

    def test_http401_reauth_once_then_revalidate(self):
        self.seed()
        self.queue(401, {"message": "fixture expired"})
        self.queue()
        self.assertEqual(self.acquire().user_id, UID)
        self.provider.assert_called_once()
        self.login.assert_called_once()
        self.assertEqual(len(self.requests), 3)

    def test_cache_lost_business_error_reauth_once(self):
        self.seed()
        self.queue(body={"success": False, "error_code": 100, "error_desc": "会话缓存丢失"})
        self.queue()
        self.assertEqual(self.acquire().user_id, UID)
        self.provider.assert_called_once()
        self.login.assert_called_once()

    def test_expiry_then_invalid_fresh_response_does_not_overwrite_cache(self):
        cache = self.seed()
        before = cache.read_bytes()
        self.queue(401, {})
        self.queue(body=form(accountId="99"))
        with self.assertRaises(ValueError):
            self.acquire()
        self.provider.assert_called_once()
        self.login.assert_called_once()
        self.assertEqual(cache.read_bytes(), before)

    def test_http403_blocks_without_login(self):
        self.seed()
        self.queue(403, {"message": "fixture denied"})
        with self.assertRaises(requests.HTTPError) as error:
            self.acquire()
        self.assertEqual(error.exception.response.status_code, 403)
        self.no_login()

    def test_business_denial_without_form_fields_blocks(self):
        self.seed()
        self.queue(body={"success": False, "error_code": "403", "error_desc": "fixture denied"})
        with self.assertRaises(ValueError):
            self.acquire()
        self.no_login()

    def test_explicit_business_denial_with_form_fields_blocks(self):
        self.seed()
        self.queue(body=form(success=False, error_code="403", error_desc="fixture denied"))
        with self.assertRaises(ValueError):
            self.acquire()
        self.no_login()

    def test_network_timeout_and_connection_error_never_read_password(self):
        self.seed()
        for exc in (requests.Timeout("synthetic"), requests.ConnectionError("synthetic")):
            with self.subTest(exc=type(exc).__name__):
                self.replies.append(exc)
                with self.assertRaises(type(exc)):
                    self.acquire()
        self.no_login()

    def test_redirect_5xx_missing_csrf_and_wrong_form_never_read_password(self):
        self.seed()
        for code, body, csrf, exception in [(302, {}, False, ValueError), (503, {}, False, requests.HTTPError),
            (200, form(), False, ValueError), (200, form(formId="wrong_form"), True, ValueError)]:
            with self.subTest(code=code, csrf=csrf, body=body):
                self.queue(code, body, csrf)
                with self.assertRaises(exception):
                    self.acquire()
        self.no_login()

    def test_failed_revalidation_disables_previous_form_actions(self):
        self.seed()
        self.queue()
        current = self.acquire()
        self.queue(403, {})
        with self.assertRaises(requests.HTTPError):
            current.open(CONSOLE)
        self.assertIsNone(current.csrf)
        with self.assertRaises(ValueError):
            current.action("offline-page", "", "loadData")
        self.no_login()

    def test_later_form_cannot_switch_validated_identity(self):
        self.seed()
        self.queue()
        current = self.acquire()
        self.queue(body=form(userId="202"))
        with self.assertRaises(ValueError):
            current.open(CONSOLE)
        self.no_login()


if __name__ == "__main__":
    unittest.main()
