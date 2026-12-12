"""Local report output checks with synthetic data only."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "report_writer.py"


class ReportWriterTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.source = Path(workspace.name) / "审查 input.json"
        self.output = self.source.with_name("result.md")

    def run_writer(self, data, output=None):
        raw = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        self.source.write_text(raw, encoding="utf-8")
        args = [sys.executable, str(SCRIPT), "--input", str(self.source)]
        if output:
            args.extend(["--output", str(output)])
        result = subprocess.run(args, text=True, capture_output=True, timeout=15)
        self.assertEqual(self.source.read_text(encoding="utf-8"), raw)
        return result

    def test_aliases_and_redaction_apply_to_the_whole_report_on_both_outputs(self):
        data_target = "https://fixture.invalid/opaque-target"
        data = {
            "target": data_target,
            "scope": "sessionId=sample-session",
            "title": "tenantId=sample-tenant",
            "findings": [
                {"id": "A1", "title": "Token 权限 | 复核", "severity": "Low",
                 "target": "internal-only", "evidence": "src/Review.java:12", "verification": ""},
                {"id": "A2", "title": "MCP", "severity": "High", "target": "internal-only",
                 "evidence": {"headers": {"Set-Cookie": "sample-cookie"}, "body": "sample-body"},
                 "recommendation": "Authorization: Bearer sample-token"},
                {"id": "A3", "title": "页面", "target": data_target,
                 "evidence": "sample-raw", "evidenceSummary": "缺少挂载证据"},
            ],
        }
        for destination in (None, self.output):
            with self.subTest(destination=destination):
                result = self.run_writer(data, destination)
                self.assertEqual(result.returncode, 0, result.stderr)
                text = destination.read_text(encoding="utf-8") if destination else result.stdout
                for secret in ("fixture.invalid", "internal-only", "sample-", data_target):
                    self.assertNotIn(secret, text + result.stdout + result.stderr)
                self.assertEqual(text.count("target-1"), 3)
                self.assertEqual(text.count("target-2"), 4)
                self.assertIn("src/Review.java:12", text)
                self.assertIn("缺少挂载证据", text)
                self.assertIn("Token 权限 \\| 复核", text)
                self.assertLess(text.index("A2"), text.index("A1"))
                self.assertEqual(text.count("unverified"), 6)

    def test_field_labels_and_multiline_raw_evidence(self):
        for fragment in ("cosmic_mcp_token=", "Cookie: a=1; b=", "erpAccountId: ", "密码：",
                         "X-API-Key: ", "credential=", "Details\n", "https://test.invalid/#", "Bearer "):
            with self.subTest(fragment=fragment):
                result = self.run_writer({"findings": [{"evidenceSummary": fragment + "sample-hidden"}]})
                self.assertEqual(result.returncode, 0)
                self.assertNotIn("sample-hidden", result.stdout + result.stderr)

    def test_raw_text_and_target_names_do_not_escape_through_other_fields(self):
        result = self.run_writer({
            "target": "https://example.invalid/entry",
            "findings": [
                {"title": "核查 EXAMPLE.invalid", "recommendation": "见 sample-target",
                 "evidence": "opaque raw value"},
                {"target": "sample-target", "title": "租户 ID：sample-tenant",
                 "evidence": "模块/查看.java:24:3", "recommendation": "账套编号=sample-account"},
            ],
        })
        self.assertEqual(result.returncode, 0)
        self.assertIn("模块/查看.java:24:3", result.stdout)
        for secret in ("example.invalid", "sample-", "opaque raw value"):
            self.assertNotIn(secret, result.stdout.lower())

    def test_markdown_cannot_inject_new_sections_or_active_content(self):
        result = self.run_writer({"findings": [{"title": "A\r\n## injected", "id": "key|id",
                                               "recommendation": "<img src='x'> ![pic](x)"}]})
        self.assertEqual(result.returncode, 0)
        self.assertNotIn("\n## injected", result.stdout)
        self.assertNotIn("<img", result.stdout)
        self.assertNotIn("![pic](", result.stdout)
        self.assertIn(r"key\|id", result.stdout)

    def test_security_class_locations_are_visible_but_host_ports_are_not_source(self):
        result = self.run_writer({"findings": [
            {"evidence": "src/TokenService.java:27"},
            {"evidenceSummary": "AuthorizationGuard.java:19 待确认"},
            {"evidence": "192.0.2.1:8080"},
            {"evidence": "private.invalid:8080"},
            {"evidenceSummary": "src/TokenService.java:27 Cookie: sample-cookie"},
        ]})
        self.assertEqual(result.returncode, 0)
        self.assertIn("src/TokenService.java:27", result.stdout)
        self.assertIn("AuthorizationGuard.java:19 待确认", result.stdout)
        for value in ("192.0.2.1", "private.invalid", "sample-cookie"):
            self.assertNotIn(value, result.stdout)

    def test_invalid_data_does_not_replace_a_report_or_echo_the_input(self):
        self.output.write_text("previous", encoding="utf-8")
        for data in ("{bad-private-input", [], {"findings": {}}, {"findings": None}, {"findings": [0]}):
            with self.subTest(data=data):
                result = self.run_writer(data, self.output)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("bad-private-input", result.stderr)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "previous")

    def test_input_is_preserved_and_empty_list_is_valid(self):
        result = self.run_writer({"findings": []}, self.source)
        self.assertEqual(result.returncode, 2)
        result = self.run_writer({"findings": []})
        self.assertEqual(result.returncode, 0)
        self.assertIn("Findings: `0`", result.stdout)
