"""Exercise the same local response checks from an independent working directory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[3] / "skills/kingdee/kingdee-openapi-client/scripts/query_check.py"


class OfflineQuery(unittest.TestCase):
    def check(self, request, rows, code=0, *, key="rows", http=200):
        with tempfile.TemporaryDirectory(prefix="独立 核对 ") as directory:
            base = Path(directory)
            req, res = base / "request.json", base / "response.json"
            req.write_text(json.dumps(request), encoding="utf-8")
            res.write_text(json.dumps({"status": True, "errorCode": 0, "data": {key: rows}}), encoding="utf-8")
            args = [sys.executable, "-B", SCRIPT, "--request", req, "--response", res, "--http-status", str(http),
                    "--path", "/v2/demo/read", "--field", "key"]
            if key != "rows":
                args += ["--rows-key", key]
            result = subprocess.run(args, cwd=base, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertTrue(result.stdout.strip(), "missing query result")
            self.assertNotIn("private-example", result.stdout + result.stderr)
            return json.loads(result.stdout)

    def test_no_reference_or_explicit_empty_params(self):
        for query in ({}, {"params": {}}):
            result = self.check(query, [{"key": False}, {"key": 0}], key="items")
            self.assertEqual((result["rows"], result["coverage"]), (2, "single_response"))
            self.assertNotIn("matched_rows", result)

    def test_row_types_duplicates_and_redacted_result(self):
        expected = {"expected_rows": [{"key": "private-example"}, {"key": 0}, {"key": 0}]}
        rows = [{"key": 0}, {"key": "private-example"}, {"key": 0}]
        self.assertEqual(self.check(expected, rows)["matched_rows"], 3)
        rows[-1] = {"key": False}
        result = self.check(expected, rows, 1)
        self.assertEqual((result["reason"], result["matched_rows"], result["missing_rows"],
                          result["unexpected_rows"]), ("row_mismatch", 2, 1, 1))

    def test_invalid_input_and_http_failure(self):
        for req in ({"params": None}, {"expected_rows": []}, {"expected_rows": None}):
            self.assertEqual(self.check(req, [{"key": 0}], 1)["status"], "fail")
        self.assertEqual(self.check({}, [{"key": "private-example"}], 1, http=400)["reason"], "query_http_error")
