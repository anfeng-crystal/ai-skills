"""Exercise the CLI query and its assertions without a live data center."""
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ENTRY = Path(__file__).resolve().parents[1] / "scripts" / "kingdee-platform.py"
spec = importlib.util.spec_from_file_location("registration_cli", ENTRY)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import environment
import openapi


class RegistrationTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            ATTACH ':memory:' AS public;
            CREATE TABLE public.t_open_apiservice (
                fnumber, furlformat, fhttpmethod, fstatus, fenable, fapiservicetype,
                fisasync, foperation, fbizobject, fmethodname, fcustomsort, fgroup
            );
            INSERT INTO public.t_open_apiservice VALUES
                ('api','/v2/app/query','1','C','1','2','0',NULL,NULL,'query ',NULL,101);
        """)
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(environment, "PROJECT_ROOT", root))
        stack.enter_context(patch.object(environment, "selected", "dev"))
        stack.callback(environment.read_profile.cache_clear)
        self.config = root / "config"
        self.config.mkdir()
        self.routes("dev", {"sys": "sys"})
        self.routes("prod", {"sys": "sys"})
        self.expected_db = "sys"
        self.read = stack.enter_context(patch.object(openapi, "cursor", side_effect=self.cursor))

    def routes(self, env, routes):
        path = self.config / f"kingdee-cli.{env}.json"
        path.write_text(json.dumps({"dbRoutes": routes}), encoding="utf-8")
        environment.read_profile.cache_clear()

    @contextmanager
    def cursor(self, route):
        self.assertEqual(route, self.expected_db)
        cursor = self.db.cursor()

        class Query:
            def execute(self, sql, params):
                cursor.execute(sql.replace("%s", "?"), params)

            def fetchall(self):
                return cursor.fetchall()

        try:
            yield Query()
        finally:
            cursor.close()

    def inspect(self, *args, env="dev"):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["kingdee-platform.py", "--env", env, "api-inspect", "/v2/app/query", *args]), \
                redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main()
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(out.getvalue() or "{}"), err.getvalue()

    def test_inspect_prefers_sys_and_accepts_eip_only(self):
        for routes, expected in (({"sys": "legacy"}, "legacy"),
                                 ({"eip": "api", "sys": "legacy"}, "legacy"),
                                 ({"eip": "api"}, "api")):
            with self.subTest(routes=routes):
                self.routes("dev", routes)
                self.expected_db = expected
                self.read.reset_mock()
                code, result, err = self.inspect()
                self.assertEqual(code, 0, err)
                self.assertEqual(result["route"], "/v2/app/query")
                self.read.assert_called_once_with(expected)

    def test_invalid_mapping_does_not_open_a_database(self):
        for routes in ({}, {"other": "unrelated"}, {"eip": " "}, {"sys": None, "eip": "api"}):
            with self.subTest(routes=routes):
                self.routes("dev", routes)
                code, _, err = self.inspect()
                self.assertEqual(code, 1)
                self.assertIn("kingdee-cli.dev.json", err)
                self.read.assert_not_called()

    def test_failed_sys_read_does_not_retry_eip(self):
        self.routes("dev", {"sys": "legacy", "eip": "api"})
        self.read.side_effect = ValueError("query failed")
        code, _, err = self.inspect()
        self.assertEqual(code, 1)
        self.assertIn("query failed", err)
        self.read.assert_called_once_with("legacy")

    def test_missing_production_profile_does_not_use_dev(self):
        (self.config / "kingdee-cli.prod.json").unlink()
        code, _, err = self.inspect(env="prod")
        self.assertEqual(code, 1)
        self.assertIn("kingdee-cli.prod.json", err)
        self.read.assert_not_called()

    def test_production_reads_the_selected_registration_without_switching_environment(self):
        for route in ("sys", "eip"):
            with self.subTest(route=route):
                self.routes("prod", {route: "prod_api"})
                self.expected_db = "prod_api"
                code, result, err = self.inspect(env="prod")
                self.assertEqual(code, 0, err)
                self.assertEqual(environment.selected, "prod")
                self.assertEqual(result["environment"], "prod")

    def test_legacy_lookup_does_not_require_registration_tables(self):
        code, result, _ = self.inspect()
        self.assertEqual(code, 0)
        self.assertEqual(result["method_name"], "POST")
        self.assertEqual(result["http_method"], "POST")
        self.assertNotIn("custom_sort_code", result)

    def test_group_cannot_satisfy_custom_sort_and_http_cannot_satisfy_handler(self):
        self.db.executescript("""
            CREATE TABLE public.t_openapi_custom_sort (fid, fnumber);
            CREATE TABLE public.t_open_customgroup (fid, fnumber);
            INSERT INTO public.t_openapi_custom_sort VALUES (201, 'target');
            INSERT INTO public.t_open_customgroup VALUES (101, 'target');
        """)
        code, row, err = self.inspect("--expect-custom-sort", "target", "--expect-handler", "POST")
        self.assertEqual(code, 1)
        self.assertIn("custom_sort_code", err)
        self.assertIn("handler_method", err)
        self.assertIsNone(row["custom_sort_code"])
        self.assertEqual(row["group_code"], "target")
        self.assertEqual(row["handler_method"], "query")
        self.db.execute("UPDATE public.t_open_apiservice SET fcustomsort = 201, fgroup = NULL")
        code, row, _ = self.inspect("--expect-custom-sort", "target", "--expect-handler", "query")
        self.assertEqual(code, 0)
        self.assertEqual(row["custom_sort_code"], "target")
        self.assertIsNone(row["group_code"])
        self.assertEqual(self.inspect("--registration")[1]["custom_sort_id"], "201")
        self.routes("dev", {"eip": "api"})
        self.expected_db = "api"
        code, row, err = self.inspect("--registration")
        self.assertEqual(code, 0, err)
        self.assertEqual(row["custom_sort_id"], "201")

    def test_ambiguous_route_and_empty_expectations_fail(self):
        self.assertEqual(self.inspect("--expect-handler", "  ")[0], 1)
        self.db.execute("INSERT INTO public.t_open_apiservice SELECT * FROM public.t_open_apiservice")
        self.assertEqual(self.inspect()[0], 1)
        self.db.execute("DELETE FROM public.t_open_apiservice")
        self.assertEqual(self.inspect()[0], 1)


if __name__ == "__main__":
    unittest.main()
