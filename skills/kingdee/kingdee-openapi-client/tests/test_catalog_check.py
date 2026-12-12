"""Exercise the CLI and validation with a synthetic transport. No network or tenant data."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import kingdee_openapi


ROUTE = "/v2/example/open/openapi_scriptapi/queryOpenApi"


def success(**data):
    return 200, json.dumps({"status": True, "errorCode": "0", "data": data}).encode()


class CatalogCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "private.json"
        self.path.write_text(json.dumps(dict(base_url="https://example.invalid/ierp", client_id="app",
            client_secret="private-secret", username="proxy", accountId="123")), encoding="utf-8")
        self.path.chmod(0o600)
        self.auth = [success(access_token="private-token", token_type="Bearer", expires_in="7200000"),
                     success(active=True, expires_in=7199980)]
        # Mirror the two observed definition counts without retaining headers, examples or tenant routes.
        self.row = dict(name="查询API清单接口", urlformat=ROUTE, status="C", httpmethod="1",
                        httpmethod_title="POST", version="2", version_title="2.0",
                        headerentryentity=[{"seq": i, "headervalue": "private-example"} for i in range(1, 4)],
                        respentryentity=[{"seq": i} for i in range(1, 35)], errorcodeentity=None)
        self.page = dict(pageNo=1, pageSize=5, totalCount=1, rows=[self.row])

    def invoke(self, response=None, *, path=ROUTE, expected=1, extra=()):
        replies = self.auth + ([response] if response is not None else [])
        with patch.object(kingdee_openapi, "request", side_effect=replies) as send, redirect_stdout(StringIO()) as out:
            code = kingdee_openapi.main(["catalog-check", "--config", str(self.path), "--path", path,
                                         "--token-header", "accesstoken", *extra])
        self.assertEqual(code, expected, out.getvalue())
        self.calls = [call.args for call in send.call_args_list]
        report = json.loads(out.getvalue())
        rendered = json.dumps(report, ensure_ascii=False)
        for marker in ("private-", "example.invalid", "queryOpenApi", "查询API清单接口", "示例地址查询"):
            self.assertNotIn(marker, rendered)
        return report

    def test_self_query_matches_exact_route_without_number_and_only_shows_counts(self):
        report = self.invoke(success(**self.page), expected=0,
                             extra=["--expect-method-code", "1", "--expect-version-code", "2"])
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["catalog"], dict(status="pass", method="POST", http_status=200, error_code="0",
            page_no=1, page_size=5, total_count=1, coverage="complete", rows=1, matched_rows=1,
            header_count=3, response_count=34, error_count=None, number_present=False,
            method_title_present=True, version_title_present=True))
        self.assertEqual([(site.path, method, route) for site, method, route, _, _ in self.calls], [
            ("/ierp", "POST", "/oauth2/getToken"), ("/ierp", "POST", "/oauth2/verifyToken"),
            ("/ierp", "POST", ROUTE)])
        self.assertEqual(json.loads(self.calls[2][3]), {"data": {"name": "queryOpenApi"}, "pageNo": 1, "pageSize": 5})
        self.assertEqual(self.calls[2][4], {"accesstoken": "private-token"})

    def test_other_registered_query_is_only_used_as_a_reference(self):
        target = "/v2/base/example/regions"
        row = dict(self.row, name="示例地址查询", urlformat=target, httpmethod="0", httpmethod_title="GET",
                   respentryentity=[{"seq": 1}, {"seq": 2}])
        args = ["--name", "示例地址查询", "--expected-path", target, "--expect-method-code", "0",
                "--expect-version-code", "2"]
        page = dict(self.page, rows=[row])
        report = self.invoke(success(**page), expected=0, extra=args)
        self.assertEqual(report["catalog"]["matched_rows"], 1)
        self.assertEqual(report["catalog"]["header_count"], 3)
        self.assertEqual(report["catalog"]["response_count"], 2)
        self.assertIsNone(report["catalog"]["error_count"])
        self.assertFalse(report["catalog"]["number_present"])
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.calls[2][2], ROUTE)
        self.assertEqual(json.loads(self.calls[2][3]), {"data": {"name": "示例地址查询"}, "pageNo": 1, "pageSize": 5})
        for changes in ({"name": "示例地址查询明细"}, {"urlformat": target + "Other"}, {"httpmethod": "1"}):
            with self.subTest(changes=changes):
                self.invoke(success(**dict(self.page, rows=[{**row, **changes}])), extra=args)

    def test_target_must_be_a_pair_and_cannot_request_the_whole_catalog(self):
        for args in (["--name", "private-name"], ["--expected-path", "/v2/base/query"],
                     ["--name", "private-name", "--expected-path", "https://example.invalid/v2/base/query"],
                     ["--name", "*", "--expected-path", "/v2/base/query"], ["--expect-method-code", " "]):
            with self.subTest(args=args):
                self.invoke(extra=args)
                self.assertEqual(self.calls, [])

    def test_only_the_catalog_route_is_allowed_before_auth(self):
        for path in ("https://example.invalid" + ROUTE, "/kapi" + ROUTE, ROUTE + "?private-query",
                     ROUTE + "#x", ROUTE + "/other", ROUTE + "\n", ROUTE.replace("/v2/", "/v1/"),
                     ROUTE.replace("example", ".."), ROUTE.replace("example", "%2e%2e"),
                     ROUTE.replace("queryOpenApi", "save"), ROUTE.replace("example", "one/two")):
            with self.subTest(path=path):
                self.assertEqual(self.invoke(path=path)["reason"], "invalid_catalog_path")
                self.assertEqual(self.calls, [])

    def test_verification_failure_stops_before_catalog(self):
        self.auth[1] = success(active=False, expires_in=100)
        report = self.invoke()
        self.assertEqual(report["reason"], "inactive")
        self.assertNotIn("catalog", report)
        self.assertEqual(len(self.calls), 2)

    def test_business_query_still_uses_get_with_its_own_parameters(self):
        replies = self.auth + [success(rows=[{"number": "item"}])]
        stream = Mock(buffer=BytesIO(b'{"params":{"key":"a b"}}'))
        with patch.object(kingdee_openapi, "request", side_effect=replies) as send, \
                patch.object(sys, "stdin", stream), redirect_stdout(StringIO()) as out:
            code = kingdee_openapi.main(["query-check", "--config", str(self.path),
                                         "--path", "/v2/base/query", "--field", "number"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["query"]["method"], "GET")
        self.assertEqual(send.call_args.args[1:], ("GET", "/v2/base/query?key=a+b", None,
                                                  {"access_token": "private-token"}))

    def test_http_errors_and_bad_envelopes_do_not_retry_or_echo(self):
        for status, body, reason in (
                (307, b"private-redirect", "query_http_error"),
                (403, b'{"errorCode":"403","message":"private-denial"}', "query_http_error"),
                (200, b'{"status":true,"errorCode":false}', "query_failed"),
                (200, b'{"status":true,"status":false}', "invalid_json"),
                (200, b'{"status":true,"errorCode":0,"data":[]}', "invalid_catalog")):
            with self.subTest(status=status, reason=reason):
                report = self.invoke((status, body))
                self.assertEqual(report["reason"], reason)
                self.assertEqual(report["catalog"]["status"], "fail")
                if status == 403:
                    self.assertEqual(report["catalog"]["error_code"], "403")
                self.assertEqual(len(self.calls), 3)

    def test_route_and_definition_must_both_match(self):
        for key, wrong in (("urlformat", ROUTE + "Other"), ("name", ""), ("number", "other"),
                           ("status", None), ("httpmethod", "0"), ("httpmethod_title", "GET"),
                           ("version", "1"), ("headerentryentity", {})):
            with self.subTest(key=key):
                page = dict(self.page, rows=[{**self.row, key: wrong}])
                report = self.invoke(success(**page), extra=["--expect-method-code", "1", "--expect-version-code", "2"])
                self.assertEqual(report["catalog"]["status"], "fail")

    def test_missing_titles_are_reported_without_inventing_labels(self):
        row = dict(self.row, name="Customized name", version="different-code")
        del row["httpmethod_title"], row["version_title"]
        report = self.invoke(success(**dict(self.page, rows=[row])), expected=0)
        self.assertFalse(report["catalog"]["method_title_present"])
        self.assertFalse(report["catalog"]["version_title_present"])

    def test_partial_inconsistent_or_ambiguous_catalog_never_passes(self):
        for changes in ({"pageSize": 50}, {"pageNo": 2}, {"pageNo": True}, {"totalCount": 2},
                        {"totalCount": 0, "rows": []}, {"totalCount": 2, "rows": [self.row, self.row]},
                        {"totalCount": 6, "rows": [self.row] + [{"urlformat": "/v2/other"}] * 4}):
            with self.subTest(changes=changes):
                report = self.invoke(success(**{**self.page, **changes}))
                self.assertEqual(report["catalog"]["status"], "fail")


if __name__ == "__main__":
    unittest.main()
