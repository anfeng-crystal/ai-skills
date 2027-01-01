"""The opt-in flow reader cannot fall back to a personal browser or shared cache."""
import argparse
from contextlib import nullcontext, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str((Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee_dev"))
import environment
import platform_auth
import runner
import serviceflows


class IsolatedFlowTests(unittest.TestCase):
    def test_status_matches_only_the_current_release_and_never_starts_a_browser(self):
        parser = argparse.ArgumentParser()
        serviceflows.add_service_flow_command(parser.add_subparsers(dest="command"))
        flow = dict(fid=9, fversion=2, fenable="0", fis_released="1", resources=[], parameters=["hidden"])
        for command in (["service-flow", "show"], ["service-flow-check"]):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                parser.parse_args([*command, "order", "--db-only", "--isolated-browser"])
            args = parser.parse_args([*command, "order", "--db-only"])
            for ids, status in (([], "missing"), ([11], "unique"), ([11, 12], "ambiguous")):
                with self.subTest(command=command, ids=ids), patch.object(serviceflows, "invoke") as invoke, \
                     patch.object(serviceflows, "emit_flow") as emit, patch.object(serviceflows, "service_flow", return_value=flow), \
                     patch.object(serviceflows, "release_ids", return_value=ids) as releases:
                    self.assertEqual(0, args.handler(args))
                    invoke.assert_not_called()
                    releases.assert_called_once_with(9, 2)
                    row = emit.call_args.args[0]
                    self.assertEqual((True, False, status), (row["released"], row["enabled"], row["releaseMatch"]))
                    self.assertEqual("11" if len(ids) == 1 else None, row["releaseId"])
                    self.assertNotIn("parameters", row)
                    with patch.dict(flow, fenable=None, fis_released=""):
                        self.assertEqual(0, args.handler(args))
                        self.assertIsNone(emit.call_args.args[0]["enabled"])
                        self.assertIsNone(emit.call_args.args[0]["released"])

    def test_legacy_check_uses_the_same_show_gate_and_handler_with_its_original_timeout(self):
        parser = argparse.ArgumentParser()
        parser.add_argument("--env")
        serviceflows.add_service_flow_command(parser.add_subparsers(dest="command"))
        with patch.object(environment, "selected", "dev"):
            for env in ("dev", "prod"):
                for flags, timeout in (([], 30), (["--isolated-browser", "--timeout", "46"], 46)):
                    args = parser.parse_args(["--env", env, "service-flow-check", "read", *flags])
                    environment.check_operation(args)
                    self.assertEqual((args.command, args.mode, args.code), ("service-flow", "show", "read"))
                    self.assertIs(args.handler, serviceflows.run_service_flow)
                    self.assertEqual((environment.selected, args.timeout, args.isolated_browser), (env, timeout, bool(flags)))

    def test_scope_rejected_before_database_or_browser(self):
        for env, selected, mode in (("prod", "dev", "show"), ("dev", "prod", "show"),
                                    ("dev", "dev", "run"), ("dev", "dev", "create"), ("prod", "prod", "release")):
            with self.subTest(env=env, mode=mode), patch.object(environment, "selected", selected), \
                    patch.object(serviceflows, "service_flow") as read:
                with self.assertRaisesRegex(ValueError, "仅支持"):
                    serviceflows.run_service_flow(argparse.Namespace(env=env, mode=mode, isolated_browser=True))
                read.assert_not_called()

    def test_runner_rejects_isolation_for_everything_except_detail_reads(self):
        for env in ("dev", "prod"):
            with self.subTest(env=env), patch.object(environment, "selected", env), \
                    patch.object(runner, "platform_settings") as settings:
                for mode, operation in (("service-flow-operation", "show"), ("service-flow-check", "run"),
                                        ("service-flow-check", None), ("metadata-import", "show")):
                    with self.assertRaisesRegex(ValueError, "仅支持"):
                        runner.invoke(mode, 15, context={"operation": operation}, isolatedBrowser=True)
                settings.assert_not_called()

    def test_isolated_show_binds_site_account_login_and_known_identity_to_selected_environment(self):
        parser = argparse.ArgumentParser()
        parser.add_argument("--env")
        serviceflows.add_service_flow_command(parser.add_subparsers(dest="command"))
        with TemporaryDirectory() as tmp, patch.object(environment, "PROJECT_ROOT", Path(tmp)), \
                patch.object(environment, "selected", "dev"):
            for label, account in (("dev", "11"), ("prod", "22")):
                environment.config_path(label).write_text(json.dumps({
                    "meta": {"apiUrl": f"https://{label}.example.test/ierp", "auth": {"accountId": account}},
                    "metadataAnalyzer": {"database": {"host": f"db-{label}.example.test"}},
                }), encoding="utf-8")
            for env, account, other in (("dev", "11", "PROD"), ("prod", "22", "DEV")):
                origin = f"https://{env}.example.test"
                session = Mock()
                session.login.return_value = nullcontext(object())
                session.cache_path.return_value = Path(tmp) / "scope.json"
                session.load_session.return_value = Mock(), "known"
                session.FormSession.return_value.user_id = "known"
                args = parser.parse_args(["--env", env, "service-flow", "show", "read", "--isolated-browser"])
                environment.check_operation(args)
                process_results = [(75, [{"step": "platform-session-required"}]), (0, [
                    {"step": "service-flow-loaded", "code": "read", "items": 2, "numberMatch": True},
                ])]
                with self.subTest(env=env), patch.dict(os.environ, {
                        f"KINGDEE_{env.upper()}_USERNAME": "user-" + env,
                        f"KINGDEE_{env.upper()}_PASSWORD": "fixture",
                        f"KINGDEE_{other}_ALLOW_SESSION_TAKEOVER": "1",
                }, clear=True), patch.object(platform_auth, "session_module", return_value=session), \
                        patch.object(serviceflows, "service_flow", return_value={"fid": 1}), \
                        patch.object(serviceflows, "emit_flow") as emit, patch.object(runner, "read_operation_routes", return_value={}), \
                        patch.object(runner.shutil, "which", return_value="node"), patch.object(runner, "browser_executable") as ego, \
                        patch.object(runner, "browser_session_cache") as shared, \
                        patch.object(runner, "run_native_process", side_effect=process_results) as process:
                    self.assertEqual(args.handler(args), 0)
                    emit.assert_called_once_with({"step": "service-flow-readback", "fid": 1})
                    session.login.assert_called_once_with(origin, account, "user-" + env, "fixture",
                                                          project_root=Path(tmp), allow_kick=False)
                    self.assertEqual(session.FormSession.call_args.kwargs["expected_user_id"], "known")
                    self.assertEqual(process.call_count, 2)
                    payload = process.call_args.args[1]
                    self.assertEqual((payload["environment"], payload["origin"], payload["account"]), (env, origin, account))
                    self.assertEqual(payload["expectedUser"], "known")
                    self.assertTrue(payload["isolatedBrowser"])
                    self.assertEqual(payload["context"]["operation"], "show")
                    self.assertFalse(Path(payload["browserSession"]["path"]).parent.exists())
                    ego.assert_not_called()
                    shared.assert_not_called()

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
                patch.object(runner, "platform_settings", return_value=({}, "https://dev.example.test", "1")), \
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
        for env in ("dev", "prod"):
            with self.subTest(env=env), patch.object(environment, "selected", env), \
                    patch.dict(os.environ, {f"KINGDEE_{env.upper()}_ALLOW_SESSION_TAKEOVER": "1"}), \
                    patch.object(platform_auth, "platform_credentials") as credentials:
                with self.assertRaisesRegex(ValueError, "接管"), platform_auth.isolated_browser_session("", "", None):
                    self.fail("unexpected browser session")
                credentials.assert_not_called()
