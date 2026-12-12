"""The opt-in flow reader cannot fall back to a personal browser or shared cache."""
import argparse
from contextlib import nullcontext
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "kingdee_dev"))
import environment
import platform_auth
import runner
import serviceflows


class IsolatedFlowTests(unittest.TestCase):
    def test_scope_rejected_before_database_or_browser(self):
        for env, mode in (("prod", "show"), ("dev", "run"), ("dev", "create")):
            with self.subTest(env=env, mode=mode), patch.object(serviceflows, "service_flow") as read:
                with self.assertRaisesRegex(ValueError, "仅支持 DEV"):
                    serviceflows.run_service_flow(argparse.Namespace(env=env, mode=mode, isolated_browser=True))
                read.assert_not_called()

    def test_do_not_accept_just_a_browser_exit_or_another_workflow(self):
        args = argparse.Namespace(env="dev", mode="show", isolated_browser=True, code="read", timeout=15)
        base = {"step": "service-flow-loaded", "code": "read", "items": 2, "numberMatch": True}
        for reply in ([], [{**base, "items": 0}], [{**base, "numberMatch": False}], [{**base, "code": "other"}]):
            with self.subTest(reply=reply), patch.object(serviceflows, "service_flow", return_value={"fid": 1}), \
                    patch.object(serviceflows, "invoke", return_value=reply):
                with self.assertRaisesRegex(ValueError, "未确认服务流程"):
                    serviceflows.run_service_flow(args)

    def test_missing_browser_is_reported_without_replaying_or_logging_in(self):
        with patch.object(environment, "selected", "dev"), \
                patch.object(runner, "dev_settings", return_value=({}, "https://dev.example.test", "1")), \
                patch.object(runner, "read_operation_routes", return_value={}), \
                patch.object(runner, "known_browser_user", return_value=None), \
                patch.object(runner.shutil, "which", return_value="node"), \
                patch.object(runner, "browser_executable") as ego, \
                patch.object(runner, "isolated_browser_session") as login, \
                patch.object(runner, "run_native_process",
                             return_value=(1, [{"step": "isolated-browser-unavailable"}])) as process:
            with self.assertRaisesRegex(ValueError, "Chromium"):
                runner.invoke("service-flow-check", 15, context={"operation": "show"}, isolatedBrowser=True)
            ego.assert_not_called()
            login.assert_not_called()
            self.assertEqual(process.call_count, 1)

    def test_temp_session_cleanup_even_when_browser_fails(self):
        fake = Mock()
        fake.login.return_value = nullcontext(object())
        fake.cache_path.return_value = Path("shared") / "scope.json"
        fake.FormSession.return_value.user_id = "verified"
        fake.save_session.side_effect = lambda path, *_: path.touch(mode=0o600)
        with patch.object(environment, "selected", "dev"), \
                patch.dict(os.environ, {"KINGDEE_CLI_SESSION_DIR": "shared", "KINGDEE_DEV_ALLOW_SESSION_TAKEOVER": ""}), \
                patch.object(platform_auth, "platform_credentials", return_value=("fixture", lambda: "fixture")), \
                patch.object(platform_auth, "session_module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "navigation failed"):
                with platform_auth.isolated_browser_session("https://dev.example.test", "1", "verified") as entry:
                    temporary = Path(entry["path"])
                    self.assertTrue(temporary.is_file())
                    self.assertNotEqual(temporary.parent, Path("shared"))
                    self.assertEqual(os.environ["KINGDEE_CLI_SESSION_DIR"], "shared")
                    raise RuntimeError("navigation failed")
            self.assertFalse(temporary.parent.exists())
            self.assertIs(fake.login.call_args.kwargs["allow_kick"], False)
            self.assertEqual(fake.FormSession.call_args.kwargs["expected_user_id"], "verified")

    def test_takeover_setting_cannot_change_an_existing_session(self):
        with patch.object(environment, "selected", "dev"), \
                patch.dict(os.environ, {"KINGDEE_DEV_ALLOW_SESSION_TAKEOVER": "1"}), \
                patch.object(platform_auth, "platform_credentials") as credentials:
            with self.assertRaisesRegex(ValueError, "接管"), platform_auth.isolated_browser_session("", "", None):
                self.fail("unexpected browser session")
            credentials.assert_not_called()
