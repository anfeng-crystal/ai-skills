"""Exercise both project configurations without a network or a browser."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "kingdee_dev"))
import api_app
import environment
import runner


class ApiAppTests(unittest.TestCase):
    def setUp(self):
        selected = patch.object(environment, "selected", "dev")
        selected.start()
        self.addCleanup(selected.stop)

    def parse(self, *args):
        parser = argparse.ArgumentParser()
        parser.add_argument("--env", default="dev")
        api_app.add_api_app_command(parser.add_subparsers(dest="command", required=True))
        return parser.parse_args(args)

    def test_project_profile_and_user_follow_the_selected_environment_for_all_modes(self):
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp)
            stack.enter_context(patch.object(environment, "PROJECT_ROOT", root))
            stack.enter_context(patch.object(runner, "browser_executable", return_value="offline"))
            stack.enter_context(patch.object(runner, "read_operation_routes", return_value={}))
            identity = stack.enter_context(patch.object(runner, "known_browser_user"))
            native = stack.enter_context(patch.object(runner, "run_native_process"))
            profiles = {"dev": ("https://first.invalid", "111", "501"), "prod": ("https://second.invalid", "222", "502")}
            for label, (origin, account, _) in profiles.items():
                config = {"metadataAnalyzer": {"database": {"host": label + ".invalid"}},
                          "meta": {"apiUrl": origin + "/ierp", "auth": {"accountId": account}}}
                (root / f"ok-cosmic.{label}.json").write_text(json.dumps(config), encoding="utf-8")
            for label in ("prod", "dev"):
                origin, account, user = profiles[label]
                identity.return_value = user
                for mode in ("show", "preview", "ensure"):
                    with self.subTest(label=label, mode=mode):
                        options = ("--name", "Demo", "--output", str(root / (label + ".json"))) if mode == "ensure" else ()
                        args = self.parse("--env", label, "api-app", mode, "Demo", *options)
                        environment.check_operation(args)
                        native.return_value = (0, [{"step": "api-app-readback", "code": "Demo", "passed": True}])
                        self.assertEqual(args.handler(args), 0)
                        identity.assert_called_with(origin, account)
                        payload = native.call_args.args[1]
                        self.assertEqual((payload["environment"], payload["origin"], payload["account"],
                                          payload["expectedUser"]), (label, origin, account, user))
                        self.assertEqual((payload["mode"], payload["context"]["operation"]), ("api-app", mode))
                        self.assertEqual(payload["context"].get("output"), options[-1] if options else None)
            self.assertEqual(native.call_count, 6)

    def test_mismatched_or_unknown_environment_is_rejected_before_lookup(self):
        with patch.object(api_app, "invoke") as browser:
            for selected, requested in (("dev", "prod"), ("prod", "dev"), ("dev", "other")):
                environment.select(selected)
                args = self.parse("--env", requested, "api-app", "show", "Demo")
                with self.assertRaisesRegex(ValueError, "环境不一致"):
                    args.handler(args)
            browser.assert_not_called()

    def test_invalid_inputs_do_not_reach_browser(self):
        with patch.object(api_app, "invoke") as browser:
            for code in ("", "a b", "a" * 21, "a/../../b"):
                with self.assertRaisesRegex(ValueError, "编码"):
                    api_app.run_api_app(self.parse("api-app", "show", code))
            for name, output in (("  ", "x.json"), ("x" * 201, "x.json"), ("Demo", "config.txt")):
                with self.assertRaises(ValueError):
                    api_app.run_api_app(self.parse("api-app", "ensure", "Demo", "--name", name, "--output", output))
            with self.assertRaisesRegex(ValueError, "任务空间"):
                api_app.run_api_app(self.parse("api-app", "show", "Demo", "--task-space", "0"))
            browser.assert_not_called()

    def test_show_requires_exact_passed_readback(self):
        args = self.parse("api-app", "show", "Demo", "--task-space", "8")
        expected = {"step": "api-app-readback", "code": "Demo", "passed": True}
        with patch.object(api_app, "invoke") as browser:
            for events in ([], [{"step": "platform-action"}], [{**expected, "code": "Other"}],
                           [{**expected, "passed": False}], [expected, expected],
                           [expected, {**expected, "passed": False}]):
                browser.return_value = events
                with self.assertRaisesRegex(ValueError, "未确认"):
                    args.handler(args)
            browser.return_value = [expected]
            self.assertEqual(args.handler(args), 0)
            browser.assert_called_with("api-app", args.timeout, taskSpaceId=8,
                                       context={"entity": "third_app", "operation": "show", "code": "Demo"})


if __name__ == "__main__":
    unittest.main()
