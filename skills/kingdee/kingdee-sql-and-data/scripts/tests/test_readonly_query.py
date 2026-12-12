import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


ENTRY = Path(__file__).resolve().parents[1] / "kingdee-readonly-query.py"
spec = importlib.util.spec_from_file_location("readonly_query", ENTRY)
query = importlib.util.module_from_spec(spec)
spec.loader.exec_module(query)


class ReadonlyQueryTests(unittest.TestCase):
    def test_project_password_does_not_change_installer_or_leak_to_next_project(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            env = Path(tmp) / "project.env"
            env.write_text("PIP_INDEX_URL=unused\nSAMPLE_DB_PASSWORD='a=b'\n", encoding="utf-8")
            self.assertEqual(query.read_password("SAMPLE_DB_PASSWORD", [env]), "a=b")
            self.assertNotIn("PIP_INDEX_URL", os.environ)
            self.assertIsNone(query.read_password("SAMPLE_DB_PASSWORD", []))
            os.environ["SAMPLE_DB_PASSWORD"] = "process"
            self.assertEqual(query.read_password("SAMPLE_DB_PASSWORD", [env]), "process")

    def test_quoted_values_and_identifiers_are_not_comments_or_statements(self):
        sql = """select 'a/*b*/c', 'don''t--cut;delete', "update", "a""--b" from public.sample"""
        self.assertEqual(query.validate_readonly_sql(sql + "; -- review"), sql)

    def test_comments_inside_values_do_not_hide_another_statement_or_a_write(self):
        for sql in ("select 'ok--'; select 2", "select '/*'; select '*/'",
                    "with t as (delete from sample returning *) select * from t",
                    "select 1 /* unfinished", "select 'unfinished"):
            with self.subTest(sql=sql), self.assertRaises(query.UsageError):
                query.validate_readonly_sql(sql)

    def test_real_comments_can_contain_quotes_semicolons_and_keywords(self):
        sql = "/* don't update; */ select 0 as amount -- '; drop\n;"
        self.assertEqual(query.validate_readonly_sql(sql), "select 0 as amount")

    def test_postgres_literal_forms_preserve_comment_markers(self):
        sql = r"""select E'O\'Reilly--2026', $tag$/*data*/;delete$tag$, $$--$$"""
        self.assertEqual(query.validate_readonly_sql(sql), sql)
        for invalid in (sql + "; select 1", "select $tag$unfinished", "select E'unclosed\\'"):
            with self.subTest(invalid=invalid), self.assertRaises(query.UsageError):
                query.validate_readonly_sql(invalid)

    def test_json_rows_are_parseable_with_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok-cosmic.dev.json").write_text("{}", encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with patch.dict(os.environ, {"KINGDEE_PROJECT_ROOT": str(root)}), \
                 patch.object(query, "metadata_db_config", return_value={"dbname": "meta"}), \
                 patch.object(query, "run_query", return_value=(["n"], [(0,), (None,)], True)), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = query.main(["--env", "dev", "--business-db", "sample", "--sql", "select 0",
                                   "--format", "json", "--verbose"])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue()), [{"n": 0}, {"n": None}])
            self.assertIn("business_db=sample", err.getvalue())
            self.assertIn("truncated", err.getvalue())

    def test_dev_config_does_not_use_prod_mapping(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "ok-cosmic.dev.json"
            config.write_text("{}", encoding="utf-8")
            (root / "config").mkdir()
            prod = root / "config" / "kingdee-readonly-mappings.prod.json"
            prod.write_text(json.dumps({"entities": {"sample": {"businessDb": "other"}}}), encoding="utf-8")
            with patch.dict(os.environ, {"KINGDEE_PROJECT_ROOT": str(root)}), \
                 patch.object(query, "metadata_db_config", return_value={"dbname": "meta"}), \
                 patch.object(query, "validate_entities", return_value=[]), \
                 patch.object(query, "print_context") as evidence:
                self.assertEqual(query.main(["--config", str(config), "--entity", "sample", "--metadata-only"]), 0)
                self.assertIsNone(evidence.call_args.args[2])
                with self.assertRaisesRegex(query.UsageError, "different environments"):
                    query.main(["--config", str(config), "--mapping", str(prod)])

    def test_driver_errors_do_not_expose_connection_details(self):
        class DriverError(Exception):
            pgcode = "08001"

        driver = Mock(Error=DriverError)
        driver.connect.side_effect = DriverError("private connection details")
        base = dict(host="test.invalid", port=5432, user="test", password="unused", connect_timeout=1)
        with patch.object(query, "psycopg2_module", return_value=driver), self.assertRaises(query.UsageError) as err:
            with query.connect_readonly(base, "sample", 10):
                self.fail("connection should not open")
        self.assertIn("08001", str(err.exception))
        self.assertNotIn("private connection details", str(err.exception))
