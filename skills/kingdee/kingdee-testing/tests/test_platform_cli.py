import argparse
import importlib.util
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ENTRY = Path(__file__).resolve().parents[1] / "scripts" / "kingdee-dev.py"
spec = importlib.util.spec_from_file_location("platform_cli", ENTRY)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class PlatformCliTests(unittest.TestCase):
    def test_help_outside_project_and_reject_same_host_before_connecting(self):
        with tempfile.TemporaryDirectory(prefix="cosmic test ") as tmp:
            project = Path(tmp) / "project files"
            project.mkdir()
            config = {"meta": {"apiUrl": "https://dev.example.invalid/ierp/", "auth": {"accountId": "11"}},
                      "metadataAnalyzer": {"database": {"host": "dev.example.invalid"}}}
            env = {**os.environ, "KINGDEE_PROJECT_ROOT": str(project)}
            for filename in ("kingdee-dev.py", "kingdee-dev-menu.py"):
                subprocess.run([sys.executable, str(ENTRY.with_name(filename)), "--help"], cwd=tmp,
                               env=env, capture_output=True, check=True)
            for label in ("dev", "prod"):
                (project / f"ok-cosmic.{label}.json").write_text(json.dumps(config), encoding="utf-8")
            code = "import sys; sys.path.insert(0,sys.argv[1]); from database import dev_settings; dev_settings()"
            run = subprocess.run([sys.executable, "-c", code, str(ENTRY.with_name("kingdee_dev"))],
                                 cwd=tmp, env=env, text=True, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("独立于生产", run.stderr)

    def test_bill_check_uses_each_requested_number(self):
        cases = [
            ("present", ["A", "B"], 0), ("present", ["A", "A"], 1),
            ("present", ["B"], 1), ("absent", [], 0), ("absent", ["B"], 1),
            (None, [], 0),
        ]
        for expectation, found, status in cases:
            with self.subTest(expectation=expectation, found=found):
                args = argparse.Namespace(mode="check", form="sample", number=["A", "B"], expect=expectation)
                rows = [{"fnumber": key} for key in found]
                with patch.object(cli, "bill_context", return_value={"form": "sample"}), \
                     patch.object(cli, "bill_rows", return_value=rows), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.bill(args), status)
                evidence = json.loads(output.getvalue())
                if expectation is None:
                    self.assertEqual(evidence, {"form": "sample", "rows": []})
                else:
                    self.assertEqual(evidence["passed"], status == 0)
                    self.assertEqual(evidence["counts"], {k: found.count(k) for k in ("A", "B")})

    def test_prod_blocks_platform_actions_before_reading_connections(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "KINGDEE_PROJECT_ROOT": tmp}
            for filename, arguments in [
                ("kingdee-dev.py", ["schedule-detect", "example"]),
                ("kingdee-dev.py", ["metadata", "import", "absent.zip"]),
                ("kingdee-dev.py", ["platform-menu", "disp", "--check-platform"]),
                ("kingdee-dev.py", ["resource", "schedule-run"]),
                ("kingdee-dev-menu.py", ["example", "--preview", "--parent", "group"]),
                ("kingdee-dev-menu.py", ["example", "--refresh"]),
            ]:
                with self.subTest(arguments=arguments):
                    result = subprocess.run([sys.executable, str(ENTRY.with_name(filename)), "--env", "prod", *arguments],
                                            cwd=tmp, env=env, text=True, capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("生产", result.stderr)
                    self.assertNotIn("No such file", result.stderr)

    def test_changed_import_scope_stops_before_upload(self):
        for approved_count, approved_hash in [(2, "digest"), (1, "previous")]:
            args = argparse.Namespace(mode="import", form="example", xlsx=Path("example.xlsx"), data_row=5,
                                      header_row=3, expect_count=approved_count, expect_sha256=approved_hash)
            with self.subTest(count=approved_count), patch.object(cli, "bill_context", return_value={"numberField": "number"}), \
                 patch.object(cli, "workbook_keys", return_value=({"A": None}, "digest", {"number"})), \
                 patch.object(cli, "invoke") as invoke, self.assertRaises(ValueError):
                cli.bill(args)
            invoke.assert_not_called()

    def test_concurrent_schedule_runs_require_attribution(self):
        args = argparse.Namespace(code="test-plan", timeout=2, verify_timeout=0)
        plan, job = [{"fid": 1, "fjobid": 2}], [{"fid": 2}]
        runs = [{"fid": 10, "ftraceid": "first", "fstatus": "FAILED"},
                {"fid": 11, "ftraceid": "other", "fstatus": "COMPLETED"}]
        for traces, expected in [(["unknown"], None), (["first"], 1), (["other"], 0)]:
            with self.subTest(traces=traces), patch.object(cli, "emit"), \
                 patch.object(cli, "read_resource", side_effect=[plan, job, [], runs]), \
                 patch.object(cli, "invoke", return_value=[{"traceIds": traces}]):
                if expected is None:
                    with self.assertRaisesRegex(ValueError, "无法唯一关联"):
                        cli.schedule_detect(args)
                else:
                    self.assertEqual(cli.schedule_detect(args), expected)
