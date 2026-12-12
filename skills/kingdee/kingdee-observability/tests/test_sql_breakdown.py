import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from analyze_logs import analyze


def sql(trace, value, duration=None):
    return {"traceId": trace, "sql": f"select * from orders where customer='{value}'",
            "durationMs": duration, "params": [value]}


def run(rows, enabled=True):
    return analyze(rows, slow_sql_ms=1000, n_plus_one_threshold=3, sql_breakdown=enabled)


class SqlBreakdownTests(unittest.TestCase):
    def test_fast_repeats_are_visible_below_slow_threshold(self):
        data = [sql("A", "customer1", 80), sql("A", "customer2", "0.25s"),
                sql("A", "customer3", 0), sql("A", "customer4", "unknown"),
                sql("B", "customer5", 123), sql("A", "customer6", 250)]
        report = run(data)
        self.assertFalse(report["slowSql"])
        self.assertEqual(2, report["summary"]["sqlGroupCount"])
        a, b = report["sqlBreakdown"]
        self.assertEqual(("A", 5, 4, 580, 250, 2), tuple(a[k] for k in (
            "traceId", "count", "timedCount", "knownDurationSumMs", "longestMs", "longestSequence")))
        self.assertEqual(("B", 1, 123), (b["traceId"], b["count"], b["knownDurationSumMs"]))
        self.assertEqual(a["sqlFingerprint"], b["sqlFingerprint"])
        self.assertNotIn("customer1", json.dumps(report))
        self.assertNotIn("orders", json.dumps(report["sqlBreakdown"]))
        self.assertNotIn("sqlBreakdown", run(data, False))

    def test_no_timing_is_distinct_from_zero_and_no_trace_stays_unattributed(self):
        result = run([sql("B", "a"), sql("Z", "b", 0), sql(None, "c"), sql(" ", "d", 3000)])
        self.assertEqual(2, result["summary"]["sqlWithoutTraceCount"])
        zero, unknown = result["sqlBreakdown"]
        self.assertEqual(0, zero["knownDurationSumMs"])
        self.assertEqual(0, unknown["timedCount"])
        for k in ("knownDurationSumMs", "longestMs", "longestSequence"):
            self.assertIsNone(unknown[k])

    def test_distinct_raw_traces_with_same_redacted_label_never_form_a_repeat(self):
        data = [sql(f"192.0.2.{n}", "sample", n) for n in (1, 2, 3)]
        report = run(data)
        self.assertEqual(3, len(report["sqlBreakdown"]))
        self.assertFalse(report["possibleNPlusOne"])
        self.assertEqual(3, report["summary"]["traceCount"])
        self.assertEqual([1, 1, 1], [tree["eventCount"] for tree in report["traceTrees"]])
        self.assertNotIn("192.0.2.", json.dumps(report))

    def test_message_duration_is_not_part_of_the_fingerprint(self):
        data = [{"traceId":"A", "message":f"SQL: select * from t where id={i} cost={i*10}ms"}
                for i in (1, 2, 3)]
        data.append({"traceId":"A","statement":"select * from t where id=4", "elapsedMs":0})
        report = run(data)
        self.assertEqual(1, report["summary"]["sqlGroupCount"])
        self.assertEqual(4, report["possibleNPlusOne"][0]["count"])
        self.assertEqual(60, report["sqlBreakdown"][0]["knownDurationSumMs"])

    def test_duration_marker_inside_sql_text_is_not_a_measurement(self):
        stmt = "SQL: select id from t where note='cost=60s'"
        report = run([{"traceId":"T", "message":stmt+" took 35ms"},
                      {"traceId":"T", "message":stmt}])
        self.assertEqual(1, report["sqlBreakdown"][0]["timedCount"])
        self.assertEqual(35, report["sqlBreakdown"][0]["knownDurationSumMs"])
        self.assertEqual([], report["slowSql"])

    def test_single_pass_input_and_list_are_equivalent(self):
        data = [sql("T", "x", 5),sql("T", "y", 8)]
        self.assertEqual(run(data), run(iter(data)))

    def test_sorted_before_cap_and_counts_full_population(self):
        report = run([sql(f"T{n}", "v", n) for n in range(102)])
        self.assertEqual(102, report["summary"]["sqlGroupCount"])
        self.assertEqual(100, len(report["sqlBreakdown"]))
        self.assertEqual(["T101", "T2"], [report["sqlBreakdown"][i]["traceId"] for i in (0,-1)])
        self.assertTrue(any("sqlBreakdown" in w and "102" in w for w in report["warnings"]))

    def test_sum_overflow_is_reported_without_nonfinite_json(self):
        report = run([sql("T", "v", 1e308)] * 2)
        self.assertIsNone(report["sqlBreakdown"][0]["knownDurationSumMs"])
        self.assertTrue(any("overflow" in w for w in report["warnings"]))
        json.dumps(report, allow_nan=False)

    def test_real_cli_retains_input_and_separates_signatures(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"input.json"
            payload = json.dumps([sql("A", "customer1", 20),
                                  {"traceId":"A", "sql":"select count(*) from orders", "durationMs": 50}])
            path.write_text(payload, encoding="utf-8")
            p = subprocess.run([sys.executable, str(SCRIPTS/"analyze_logs.py"),
                                "--input", str(path), "--sql-breakdown"],
                               text=True, capture_output=True)
            self.assertEqual(0, p.returncode, p.stderr)
            self.assertEqual(payload, path.read_text(encoding="utf-8"))
            rows = json.loads(p.stdout)["sqlBreakdown"]
            self.assertEqual(2, len({r["sqlFingerprint"] for r in rows}))
            self.assertEqual([2, 1], [r["firstSequence"] for r in rows])


if __name__ == "__main__":
    unittest.main()
