import importlib.util
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


SCRIPTS = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-observability") / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("monitor_cli", SCRIPTS / "monitor-logs.py")
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


class MonitorCliTests(unittest.TestCase):
    def test_trace_summary_uses_only_matching_errors_and_keeps_ordered_receipt(self):
        parser = monitor.build_parser()
        query = ["query", "--scope", "test", "--approval-ref", "approval",
                 "--start", "2026-01-01T09:00:00+08:00", "--end", "2026-01-01T09:20:00+08:00",
                 "--trace-id", "0123456789abcdef", "--brief"]
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            monitor.check_args(parser, parser.parse_args(query))
        args = parser.parse_args(query + ["--output", "test.jsonl"])
        monitor.check_args(parser, args)
        rows = [dict(time=t, level="ERROR", message="select * from test", logtags=dict(traceId=trace))
                for t, trace in [("2026-01-01T09:02:00+08:00", args.trace_id), ("2026-01-01T01:01:00Z", args.trace_id),
                                 ("2026-01-01T01:00:00Z", "other")]]
        def check():
            sink, out = io.StringIO(), io.StringIO()
            with redirect_stdout(out), patch.object(monitor, "fetch", return_value=(rows, [])):
                self.assertEqual(0, monitor.run_query(None, args, {}, sink))
            self.assertNotIn("select *", sink.getvalue() + out.getvalue())
            return json.loads(out.getvalue()), sink.getvalue().splitlines()
        result, lines = check()
        self.assertEqual((2, 2, 1), (result["line"], len(lines), result["ignored"]))
        rows[1]["time"] = "unknown"
        self.assertEqual("unordered", check()[0]["status"])
        rows.clear()
        with redirect_stderr(io.StringIO()):
            self.assertEqual("no-match", check()[0]["status"])

    def test_environment_and_window_are_checked_before_login(self):
        query = ["query", "--scope", "test", "--approval-ref", "case",
                 "--start", "2026-01-01T09:00:00+08:00", "--end", "2026-01-01T11:00:00+08:00"]
        for flags in (["--env", "prod"], ["--config", "monitor-prod.json"],
                      ["--session", "monitor-prod-session.json"]):
            with self.subTest(flags=flags), patch.object(sys, "argv", ["monitor", *query, *flags]), \
                 patch.object(monitor, "configuration") as read_config, redirect_stderr(io.StringIO()):
                self.assertEqual(monitor.main(), 1)
                read_config.assert_not_called()

    def test_event_identifiers_are_redacted_by_key(self):
        event = monitor.normalized_event({"tenantId": "tenant-A", "accountId": 123, "userName": "example",
                                          "ip": "127.0.0.1", "eventName": "Timeout"}, {})
        for key in ("tenantId", "accountId", "userName", "ip"):
            self.assertEqual(event[key], "[REDACTED]")
