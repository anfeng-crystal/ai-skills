import json
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"


class AcceptanceTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root / "Bill.java").write_text("class Bill {}", encoding="utf-8")

    def record(self, name, calls, rows="id,value\n1,\n2,0\n", scope="org-1"):
        result = self.root / (name + ".csv")
        result.write_text(rows, encoding="utf-8")
        record = {"context": {"scope": scope, "environment": "fixture", "dataset": "one"},
                  "scenarios": {"query": {"result": result.name, "metric": "calls", "samples": calls}}}
        (self.root / (name + ".json")).write_text(json.dumps(record), encoding="utf-8")

    def run_comparison(self):
        proc = subprocess.run([sys.executable, str(SCRIPTS / "cosmic-post-check.py"), "Bill.java",
                               "--json", "--compare-performance", "old.json", "new.json"],
                              cwd=self.root, capture_output=True, text=True)
        result = json.loads(proc.stdout)
        self.assertEqual(proc.returncode == 0, result["summary"]["passed"])
        return [x["message"] for x in result["issues"] if x["rule_id"] == "PERF-001"]

    def test_comparable_observations_and_business_output(self):
        self.record("old", [10, 11, 9])
        self.record("new", [3, 4, 3], "\ufeffid,value\r\n1,\r\n2,0\r\n")
        self.assertEqual([], self.run_comparison())
        for rows in ("id,value\n2,0\n1,\n", "id,value\n1,0\n2,0\n", "id,value\n1,\n"):
            with self.subTest(rows=rows):
                self.record("new", [3], rows)
                self.assertTrue(self.run_comparison())

    def test_regression_missing_evidence_and_scope_drift(self):
        self.record("old", [3])
        for samples, scope in (([4], "org-1"), ([3], "org-1"), ([1], "org-2"),
                               ([], "org-1"), ([False], "org-1")):
            with self.subTest(samples=samples, scope=scope):
                self.record("new", samples, scope=scope)
                self.assertTrue(self.run_comparison())
        (self.root / "new.json").unlink()
        self.assertTrue(self.run_comparison())

    def test_no_rows_need_a_real_header(self):
        for csv_text in ("", "\n", ",  \n", '"  ",\t\n', " ,\n1,C\n"):
            with self.subTest(csv_text=csv_text):
                self.record("old", [8], csv_text)
                self.record("new", [2], csv_text)
                self.assertTrue(self.run_comparison())
        self.record("old", [8], "id,state\n")
        self.record("new", [2], "id,state\n")
        self.assertEqual([], self.run_comparison())

    def test_duplicate_scenario_cannot_hide_a_regression(self):
        self.record("old", [8])
        self.record("new", [2])
        path = self.root / "new.json"
        raw = path.read_text(encoding="utf-8")
        regressed = json.loads(raw)["scenarios"]["query"]
        regressed["samples"] = [99]
        path.write_text(raw.replace('"query":', f'"query": {json.dumps(regressed)}, "query":'),
                        encoding="utf-8")
        self.assertTrue(self.run_comparison())

    def test_documented_metadata_examples_use_the_shipped_parser(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            parser = runpy.run_path(str(SCRIPTS / "cosmic-form-metadata.py"))["build_parser"]()
        finally:
            sys.path.pop(0)
        doc = (SKILL / "README.md").read_text(encoding="utf-8")
        examples = re.findall(r"python3? scripts/cosmic-form-metadata\.py ([^\x60\n]+)", doc)
        self.assertTrue(examples)
        for example in examples:
            with self.subTest(example=example):
                args = parser.parse_args(shlex.split(example))
                self.assertEqual("get", args.command)
                self.assertTrue(args.form_id or args.bill_name)


if __name__ == "__main__":
    unittest.main()
