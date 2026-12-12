"""Offline checks for the metadata analyzer's command-line entry points."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib import import_module
from pathlib import Path
from unittest.mock import Mock, patch


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))


class QuickQueryConfigTest(unittest.TestCase):
    def test_search_uses_project_credentials_without_jar_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            config_path = project / "config" / "ok-cosmic.dev.json"
            config_path.parent.mkdir()
            key = "METADATA_TEST_PASSWORD"
            config = {
                "project": {"root": ".."},
                "metadataAnalyzer": {
                    "enabled": True,
                    "envFiles": ["project.env"],
                    "database": {"envFiles": ["database.env"], "passwordEnv": key, "password": "legacy"},
                },
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            files = [
                project / "project.env", project / "database.env", config_path.with_suffix(".env"),
                config_path.parent / ".env", project / ".env",
            ]
            for index, path in enumerate(files):
                path.write_text(f"{key}=file-{index}\n", encoding="utf-8")

            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                quick = import_module("quick-query")
            driver = Mock()
            driver.connect.return_value.cursor.return_value.fetchall.return_value = []
            argv = ["quick-query.py", "--config", str(config_path), "--search", "example"]
            with patch.dict(os.environ, {key: "process"}), patch.dict(sys.modules, {"psycopg2": driver}), \
                 patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                self.assertEqual(quick.main(), 0)
                self.assertEqual(driver.connect.call_args.kwargs["password"], "process")
                del os.environ[key]
                for index, path in enumerate(files):
                    with self.subTest(source=path):
                        self.assertEqual(quick.main(), 0)
                        self.assertEqual(driver.connect.call_args.kwargs["password"], f"file-{index}")
                    path.unlink()
                self.assertEqual(quick.main(), 0)
                self.assertEqual(driver.connect.call_args.kwargs["password"], "legacy")


class PluginArgumentsTest(unittest.TestCase):
    def test_help_and_invalid_arguments_finish_before_configuration(self):
        plugins = import_module("analyze-plugins")
        script = SCRIPTS / "analyze-plugins.py"
        cases = [
            ([], 0), (["-h"], 0), (["--help"], 0),
            (["example", "--output"], 2), (["example", "--unknown"], 2),
        ]
        for args, status in cases:
            with self.subTest(args=args):
                output = io.StringIO()
                with patch.object(sys, "argv", [str(script), *args]), \
                     patch.object(plugins, "load_config", side_effect=AssertionError("read config")), \
                     redirect_stdout(output), redirect_stderr(output), self.assertRaises(SystemExit) as exit_status:
                    plugins.main()
                self.assertEqual(exit_status.exception.code, status)
                self.assertIn(script.name, output.getvalue())


if __name__ == "__main__":
    unittest.main()
