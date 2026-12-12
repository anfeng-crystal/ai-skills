"""Offline contract validation. Real endpoint and permission checks use the separately configured CLI."""
from argparse import Namespace
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from query_check import InvalidResponse, check_query, prepare_query


class QueryCheckTests(unittest.TestCase):
    def setUp(self):
        self.args = Namespace(path="/v2/base/example/query", rows_key="rows", field=["id", "label"])
        self.rows = [{"id": "100", "label": "one"}, {"id": "200", "label": "two"}]

    def prepare(self, **doc):
        return prepare_query(self.args, BytesIO(json.dumps(doc).encode("utf-8")))

    def check(self, rows=None, *, status=200, expected=None, params=None, meta=None, **changes):
        self.result = {"status": "fail", "http_status": status}
        payload = {"status": True, "errorCode": "0", "message": "redaction-marker",
                   "data": {"rows": self.rows if rows is None else rows, **(meta or {})}, **changes}
        source = {} if expected is None else {"expected_rows": expected}
        _, params, reference = self.prepare(params=params or {}, **source)
        check_query(json.dumps(payload), self.args, params, reference, self.result)

    def test_only_registered_relative_routes_can_reach_authentication(self):
        for path in ("https://other.invalid/v2/p/q", "//other.invalid", "/kapi/v2/p/q", "/v2/p/../q",
                     "/v2/p/%2e%2e", "/v2/p/a%2fb", "/v2/p/q#x", "/v2/p/q?x=1", "/v2/p/\\other",
                     "/v2/p//x", "/oauth2/getToken", "/v2/p/q\n"):
            self.args.path = path
            with self.subTest(path=path), self.assertRaisesRegex(InvalidResponse, "^invalid_query_path$"):
                self.prepare()

    def test_parameters_are_encoded_and_never_mixed_into_the_path(self):
        route, _, _ = self.prepare(params={"filter.id": 123, "title": "a&b #?", "enabled": True})
        self.assertEqual(route, "/v2/base/example/query?filter.id=123&title=a%26b+%23%3F&enabled=true")
        for params in ({"Access_Token": "x"}, {"client-secret": "x"}, {"id": []}, {"id": None},
                       {"id": {"a": 1}}, {"field&name": "value"}, {"id": "a" * 8193}):
            with self.subTest(params=type(params)), self.assertRaises(InvalidResponse):
                self.prepare(params=params)

    def test_strict_input_and_required_fields(self):
        for payload in (b'{"params":{},"params":{}}', b'{"params":{"a":NaN}}', b'{"expected_rows":[]}',
                        b'{"url":"https://other.invalid"}', b'{}' + b" " * 1048576):
            with self.assertRaises(InvalidResponse):
                prepare_query(self.args, BytesIO(payload))
        for fields in (["id", "id"], ["a?b"], [""]):
            self.args.field = fields
            with self.assertRaises(InvalidResponse):
                self.prepare()

    def test_matching_pages_are_order_independent_and_only_counts_are_reported(self):
        self.check(self.rows[::-1], expected=self.rows, params={"pageNo": 1,"pageSize": 20},
                   meta={"pageNo": 1, "pageSize": 20, "totalCount": "2"})
        self.assertEqual(self.result, {"status": "pass", "http_status": 200, "error_code": "0",
            "field_count": 2, "rows": 2, "page_no": 1, "page_size": 20, "total_count": 2,
            "coverage": "complete", "expected_rows": 2, "matched_rows": 2, "missing_rows": 0, "unexpected_rows": 0})

    def test_values_remain_paired_and_duplicate_rows_are_not_lost(self):
        for sample, matched in (([self.rows[0]] * 2, 1), ([{"id": "100", "label": "two"},
                {"id": "200", "label": "one"}], 0), ([{"id": 100, "label": "one"},self.rows[1]], 1)):
            with self.subTest(sample=sample), self.assertRaisesRegex(InvalidResponse, "^row_mismatch$"):
                self.check(sample, expected=self.rows)
            self.assertEqual(self.result["matched_rows"], matched)
            self.assertEqual(self.result["missing_rows"], 2 - matched)
            self.assertEqual(self.result["unexpected_rows"], 2 - matched)
            self.assertEqual(self.result["status"], "fail")

    def test_incomplete_results_and_metadata_cannot_claim_complete_coverage(self):
        self.check(meta={"pageNo": 2, "pageSize": 2, "totalCount": 5})
        self.assertEqual(self.result["coverage"], "one_page")
        self.check()
        self.assertEqual(self.result["coverage"], "single_response")
        for meta in ({"pageNo": 1}, {"pageNo": False, "pageSize": 2, "totalCount": 2},
                     {"pageNo": 1,"pageSize": 20,"totalCount": 1},{"pageNo": 2,"pageSize": 2,"totalCount": 6}):
            with self.subTest(meta=meta), self.assertRaises(InvalidResponse):
                self.check(meta=meta,params={"pageNo": 1})

    def test_redirect_error_envelope_and_empty_data_are_rejected(self):
        for status in (204, 301, 302, 307, 308, 401, 403, 500):
            with self.subTest(status=status), self.assertRaisesRegex(InvalidResponse,"^query_http_error$"):
                self.check(status=status)
        for changes in ({"errorCode": "403"}, {"errorCode": False}, {"data": None}, {"data":{"rows":[]}},
                        {"data": {"rows": [{}]}}, {"data": {"rows": [{"id": 1, "label":"  "}]}}, {"data": []}):
            with self.subTest(changes=changes), self.assertRaises(InvalidResponse):
                self.check(**changes)
        with self.assertRaisesRegex(InvalidResponse, "^query_failed$"):
            check_query(b'{"status":false,"errorCode":"0"}', self.args, {}, None, {"http_status": 200})

    def test_alternate_row_property_and_scalar_false_are_valid(self):
        self.args.rows_key = "items"
        self.check(data={"items":[{"id":0,"label":False}]})
        self.assertEqual(self.result["status"], "pass")
        self.assertEqual(self.result["rows"], 1)

    def test_cli_does_not_echo_a_rejected_destination_or_query_value(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "private.json"
            config.write_text(json.dumps(dict(base_url="https://example.invalid/ctx", client_id="app",
                client_secret="synthetic-secret", username="demo",accountId="123")),encoding="utf-8")
            config.chmod(0o600)
            for path, reason in (("//other.invalid/private", "invalid_query_path"),
                                 ("/v2/base/example/query","invalid_parameters")):
                proc = subprocess.run([sys.executable,"-B",str(SCRIPTS/"kingdee_openapi.py"),"query-check",
                    "--config",str(config),"--field","id","--path",path],input='{"params":{"access_token":"private-value"}}',
                    text=True,capture_output=True,timeout=10)
                self.assertEqual(proc.returncode,1)
                self.assertEqual(proc.stderr,"")
                self.assertEqual(json.loads(proc.stdout),{"status":"fail","token_kind":"access_token","reason":reason})


if __name__ == "__main__":
    unittest.main()
