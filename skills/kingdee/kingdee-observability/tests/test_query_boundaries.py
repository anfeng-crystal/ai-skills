"""Read boundaries at the query, Monitor request and analyzer interfaces."""
from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import analyze_logs
from validate_query_plan import validate_plan

spec = importlib.util.spec_from_file_location("bounded_monitor", SCRIPTS / "monitor-logs.py")
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


def plan(**changes):
    return dict({"mode": "prod-readonly", "scopeId": "incident", "targetRef": "prod-a",
                 "approvalRef": "approved-read", "queryType": "trace",
                 "filters": {"traceId": "trace-a"}, "maxRecords": 5, "redaction": True},
                **changes)


class PlanTests(unittest.TestCase):
    def test_non_string_or_blank_scope_and_approval_are_not_authority(self):
        for key in ("scopeId", "targetRef", "approvalRef"):
            for value in (True, ["value"], {"ref": 1}, "  ", "a\nb"):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate_plan(plan(**{key: value}))

    def test_exact_trace_and_valid_times_only(self):
        for filters in ({"traceId": True}, {"traceId": ["a"]}, {"traceId": "*"},
                        {"traceId": " "}, {"traceId": "a", "start": None, "end": None},
                        {"traceId": "a", "service": " "}, {"traceId": "a", "keyword": "Bearer private"},
                        {"traceId": "a", "start": "0001-01-01T00:00:00+08:00", "end": "bad"}):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                validate_plan(plan(filters=filters))
        for key in ("mode", "queryType"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_plan(plan(**{key: []}))

    def test_bad_timestamp_does_not_expose_the_raw_value(self):
        with self.assertRaises(ValueError) as caught:
            validate_plan(plan(filters={"traceId": "a", "start": "private-text", "end": "x"}))
        self.assertNotIn("private-text", str(caught.exception))

    def test_digest_binds_filters_even_when_redacted(self):
        a = validate_plan(plan(filters={"traceId": "a", "accountId": "sensitive-A"}))
        b = validate_plan(plan(filters={"traceId": "a", "accountId": "sensitive-B"}))
        self.assertNotIn("sensitive-", json.dumps([a, b]))
        self.assertEqual(a["plan"], b["plan"])
        self.assertNotEqual(a["contractDigest"], b["contractDigest"])
        reordered = validate_plan(plan(filters={"accountId": "sensitive-A", "traceId": "a"}))
        self.assertEqual(a, reordered)

    def test_same_instant_checked_with_offsets_and_time_limit_inclusive(self):
        filters = {"start": "2026-12-01T08:00:00+08:00", "end": "2026-12-01T01:00:00Z"}
        self.assertTrue(validate_plan(plan(queryType="time-window", filters=filters))["valid"])
        for end in ("2026-12-01T00:00:00Z", "2026-12-01T01:00:00.001Z"):
            with self.subTest(end=end), self.assertRaises(ValueError):
                validate_plan(plan(queryType="time-window", filters=dict(filters, end=end)))


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.flags = ["--scope", "incident", "--approval-ref", "ref"]
        self.query = ["query", *self.flags, "--start", "2026-12-01T00:00:00Z",
                      "--end", "2026-12-01T02:00:00Z"]
        self.sizes = []
        self.client = monitor.Client("https://example.invalid/monitor/eye/")
        self.settings = {"datasource": False, "logKeywordEncryptEnable": False}
        self.client.checked = self.checked
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(redirect_stdout(self.stdout))
        stack.enter_context(redirect_stderr(self.stderr))

    def checked(self, path, data=None, method="POST"):
        if method == "GET":
            query = monitor.urllib.parse.parse_qs(monitor.urllib.parse.urlsplit(path).query)
            self.sizes.append(int(query["size"][0]))
            return {"eventDataList": self.responses.pop(0)}
        self.assertEqual("logQuery", path)
        self.sizes.append(data["size"])
        return self.responses.pop(0)

    def test_windows_request_only_the_remaining_rows_and_stop_at_cap(self):
        for source in ("log", "event"):
            with self.subTest(source=source):
                self.sizes.clear()
                self.responses = [[{"message": "a"}, {"message": "b"}], [{"message": "c"}]]
                args = monitor.build_parser().parse_args([*self.query, "--limit", "3", "--source", source])
                monitor.run_query(self.client, args, self.settings, None)
                self.assertEqual([3, 1], self.sizes)
        self.assertIn("上限", self.stderr.getvalue())

    def test_empty_query_has_no_jsonl_rows_and_distinct_diagnostic(self):
        self.responses = [[], []]
        args = monitor.build_parser().parse_args(self.query)
        self.assertEqual(0, monitor.run_query(self.client, args, self.settings, None))
        self.assertEqual([100, 100], self.sizes)
        self.assertEqual("", self.stdout.getvalue())
        self.assertIn("未查到", self.stderr.getvalue())
        self.assertNotIn("上限", self.stderr.getvalue())

    def test_dev_watch_can_retain_a_large_explicit_cumulative_stop(self):
        args = monitor.build_parser().parse_args(["watch", *self.flags, "--service", "demo",
            "--env", "dev", "--duration", "0", "--limit", "50", "--max-total", "6000"])
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        monitor.validate(args, start, start + timedelta(seconds=60))
        self.assertEqual(6000, args.max_total)

    def test_no_extra_fetch_and_no_overflow_if_server_ignores_size(self):
        for first in ([{"message": "a"}], [{"message": "a"}, {"message": "extra"}]):
            with self.subTest(first=first):
                self.sizes.clear()
                self.stdout.seek(0)
                self.stdout.truncate()
                self.responses = [first, [{"message": "later"}]]
                args = monitor.build_parser().parse_args([*self.query, "--limit", "3", "--max-total", "1"])
                self.assertEqual(2, monitor.run_query(self.client, args, self.settings, None))
                self.assertEqual([1], self.sizes)
                self.assertEqual(["a"], [json.loads(x)["message"] for x in self.stdout.getvalue().splitlines()])

    def test_watch_sends_remaining_cap_and_counts_overlap_before_deduplication(self):
        args = monitor.build_parser().parse_args(["watch", *self.flags, "--service", "demo",
            "--env", "prod", "--duration", "10", "--interval", "5", "--limit", "100", "--max-total", "2"])
        self.responses = [[{"message": "a"}], [{"message": "a"}], [{"message": "third"}]]
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with patch.object(monitor, "datetime") as clock, patch.object(monitor.time, "sleep"):
            clock.now.side_effect = [start, start + timedelta(seconds=2), start, start,
                                     start + timedelta(seconds=10), start]
            monitor.run_watch(self.client, {}, args, self.settings, None, None)
        self.assertEqual([2, 1], self.sizes)
        self.assertEqual(1, len(self.stdout.getvalue().splitlines()))
        self.assertIn("上限", self.stderr.getvalue())

    def test_blank_watch_filters_and_unrepresentable_windows_fail_before_config(self):
        for options in (["watch", *self.flags, "--service", "  "],
                        ["watch", *self.flags, "--class-name", "  "],
                        ["query", *self.flags, "--start", "2026-12-01T00:00:00.250Z",
                         "--end", "2026-12-01T00:01:00Z", "--source", "event"],
                        ["query", *self.flags, "--start", "2026-12-01T00:00:00.000001Z",
                         "--end", "2026-12-01T00:01:00Z"]):
            with self.subTest(options=options), patch.object(sys, "argv", ["monitor", *options]), \
                    patch.object(monitor, "configuration", side_effect=OSError) as read:
                try:
                    code = monitor.main()
                except SystemExit as exc:
                    code = exc.code
                self.assertNotEqual(0, code)
                read.assert_not_called()


class EvidenceTests(unittest.TestCase):
    def test_monitor_event_details_and_instance_survive_analysis(self):
        row = monitor.normalized_event({"instanceId": "pod-b", "traceId": "trace",
            "message": "Error in worker token=synthetic-secret", "accountId": "sensitive-A"}, {})
        result = analyze_logs.analyze([row], slow_sql_ms=1000, n_plus_one_threshold=3)
        self.assertNotIn("synthetic-secret", json.dumps(result))
        self.assertNotIn("sensitive-A", json.dumps(result))
        self.assertEqual(1, result["summary"]["exceptionCount"])
        self.assertEqual("pod-b", result["exceptions"][0]["instance"])
        self.assertEqual("pod-b", result["traceTrees"][0]["roots"][0]["instance"])

    def test_report_explains_capped_evidence_and_retains_full_counts(self):
        events = [{"level": "ERROR", "traceId": str(x)} for x in range(101)]
        result = analyze_logs.analyze(events, slow_sql_ms=1000, n_plus_one_threshold=3)
        self.assertEqual(101, result["summary"]["exceptionCount"])
        self.assertEqual(100, len(result["exceptions"]))
        for key in ("exceptions", "traceTrees"):
            self.assertTrue(any(key in msg and "101" in msg for msg in result["warnings"]))

    def test_blank_production_reference_rejected_by_analysis_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "trace.json"
            source.write_text("[]", encoding="utf-8")
            proc = subprocess.run([sys.executable, str(SCRIPTS / "analyze_logs.py"),
                "--input", str(source), "--source-mode", "prod-readonly", "--approval-ref", "  "],
                capture_output=True, text=True)
            self.assertEqual(2, proc.returncode)
            self.assertEqual("", proc.stdout)
