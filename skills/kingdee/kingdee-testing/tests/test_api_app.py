"""Validate the DEV-only OpenAPI application command before launching a browser."""
import argparse
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "kingdee_dev"))
import api_app
import environment


class ApiAppTests(unittest.TestCase):
    def parse(self, *args):
        parser = argparse.ArgumentParser()
        parser.add_argument("--env", default="dev")
        api_app.add_api_app_command(parser.add_subparsers(dest="command", required=True))
        return parser.parse_args(args)

    def test_production_rejected_before_any_lookup(self):
        with patch.object(api_app, "invoke") as browser, patch.object(environment, "selected", "dev"):
            for mode in ("show", "preview", "ensure"):
                options = ("--name", "Demo", "--output", "private.json") if mode == "ensure" else ()
                args = self.parse("--env", "prod", "api-app", mode, "Demo", *options)
                with self.assertRaisesRegex(ValueError, "生产"):
                    environment.check_operation(args)
                with self.assertRaisesRegex(ValueError, "DEV"):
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
                           [{**expected, "passed": False}]):
                browser.return_value = events
                with self.assertRaisesRegex(ValueError, "未确认"):
                    args.handler(args)
            browser.return_value = [expected]
            self.assertEqual(args.handler(args), 0)
            browser.assert_called_with("api-app", args.timeout, taskSpaceId=8,
                                       context={"entity": "third_app", "operation": "show", "code": "Demo"})


if __name__ == "__main__":
    unittest.main()
