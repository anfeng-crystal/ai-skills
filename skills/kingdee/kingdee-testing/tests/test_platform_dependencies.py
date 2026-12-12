"""Exercise both installed CLI entry points with an offline wheel directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def wheel(directory, package, version, module, source):
    stem = package.replace("-", "_") + "-" + version
    info = stem + ".dist-info"
    with ZipFile(directory / f"{stem}-py3-none-any.whl", "w") as archive:
        archive.writestr(f"{module}/__init__.py", source)
        archive.writestr(f"{info}/METADATA", f"Metadata-Version: 2.1\nName: {package}\nVersion: {version}\n")
        archive.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        archive.writestr(f"{info}/RECORD", "".join(name + ",,\n" for name in archive.namelist()))


class PlatformDependenciesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.cache = self.root / "shared cache"
        self.wheels = self.root / "private-index-name with spaces"
        self.wheels.mkdir()
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("KINGDEE_", "PIP_", "PYTHON"))}
        self.env.update(
            KINGDEE_PROJECT_ROOT=str(self.root),
            KINGDEE_METADATA_SCRIPTS=str(self.root / "absent"),
            KINGDEE_TESTING_CACHE_DIR=str(self.cache),
            PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_NO_CACHE_DIR="1",
            PIP_FIND_LINKS=self.wheels.as_uri(), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
        )

    def cli(self, name, *args):
        return subprocess.run(
            [sys.executable, "-S", str(SCRIPTS / f"kingdee-{name}.py"), *args],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=90,
        )

    def test_help_rejected_and_invalid_arguments_stay_offline(self):
        for name in ("menu", "platform", "dev", "dev-menu"):
            self.assertEqual(self.cli(name, "--help").returncode, 0)
        for name, args in (
            ("menu", ["form", "--mount"]),
            ("menu", ["form", "--env", "prod", "--refresh"]),
            ("platform", ["--env", "prod", "schedule-detect", "example"]),
            ("platform", ["api-metadata", "invalid!"]),
            ("platform", ["api-inspect", "not-a-route"]),
            ("platform", ["metadata", "inspect", "absent.zip"]),
            ("platform", ["bill", "check", "form", "number", "--timeout", "0"]),
            ("platform", ["bill", "import", "form", "absent.xlsx"]),
        ):
            with self.subTest(args=args):
                result = self.cli(name, *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("无法准备", result.stderr)
        self.assertFalse(self.cache.exists())

    def test_existing_python_environment_takes_precedence(self):
        (self.root / "psycopg2.py").write_text("class Error(Exception): pass\n")
        self.env["PYTHONPATH"] = str(self.root)
        result = self.cli("menu", "form")
        self.assertIn("KINGDEE_METADATA_SCRIPTS", result.stderr)
        self.assertFalse(self.cache.exists())

    def test_menu_installs_only_driver_reuses_and_repairs_it(self):
        wheel(self.wheels, "psycopg2-binary", "2.9.12", "psycopg2", "class Error(Exception): pass\n")
        result = self.cli("menu", "form")
        self.assertIn("KINGDEE_METADATA_SCRIPTS", result.stderr)
        driver, = self.cache.rglob("psycopg2/__init__.py")
        self.assertEqual(len(list(self.cache.rglob("*.dist-info"))), 1)
        self.env["PIP_FIND_LINKS"] = str(self.root / "empty")
        result = self.cli("dev-menu", "form")
        self.assertIn("KINGDEE_METADATA_SCRIPTS", result.stderr)
        driver.write_text("import missing_extension\n")
        self.env["PIP_FIND_LINKS"] = self.wheels.as_uri()
        result = self.cli("menu", "form")
        self.assertIn("KINGDEE_METADATA_SCRIPTS", result.stderr)
        self.assertNotIn("missing_extension", driver.read_text())
        driver.unlink()
        result = self.cli("menu", "form")
        self.assertIn("KINGDEE_METADATA_SCRIPTS", result.stderr)
        self.assertTrue(driver.is_file())

    def test_platform_continues_same_command_without_db_or_replay(self):
        # A local HTTP double records the call before a second lazy import.
        wheel(self.wheels, "requests", "2.32.5", "requests", """
from pathlib import Path
class Session:
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def post(self, url, json, **kwargs):
        with Path("calls").open("a") as stream:
            stream.write(json["data"]["formId"] + "\\n")
        import openpyxl
        return self
    status_code = 200
    ok = True
    def json(self):
        return {"status": True, "data": {"code": "200", "entityFields": [{}], "form": {"formId": "demo"}}}
""")
        wheel(self.wheels, "python-dotenv", "1.2.1", "dotenv", "def dotenv_values(path): return {}\n")
        wheel(self.wheels, "openpyxl", "3.1.5", "openpyxl", "")
        for label in ("dev", "prod"):
            config = {
                "metadataAnalyzer": {"database": {"host": f"{label}.invalid"}},
                "meta": {"apiUrl": "https://dev.invalid", "auth": {"accountId": "7", "type": "access_token"},
                         "endpoints": {"getMetaFields": "https://dev.invalid/ierp/fields"}},
            }
            (self.root / f"ok-cosmic.{label}.json").write_text(json.dumps(config))
        self.env["KINGDEE_DEV_OPENAPI_ACCESS_TOKEN"] = "test-only"
        result = self.cli("dev", "api-metadata", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["form"], "demo")
        self.assertEqual((self.root / "calls").read_text(), "demo\n")
        self.assertFalse(list(self.cache.rglob("psycopg2*")))

    def test_failure_enforces_declared_ranges_and_does_not_print_pip_output(self):
        wheel(self.wheels, "psycopg2-binary", "2.8", "psycopg2", "class Error(Exception): pass\n")
        result = self.cli("menu", "form")
        self.assertEqual(result.returncode, 1)
        self.assertIn("无法准备 psycopg2-binary", result.stderr)
        self.assertNotIn("private-index-name", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_api_app_show_resolves_imports_before_a_single_browser_invocation(self):
        # No site packages or network. The browser double deliberately stops at the transport boundary.
        wheel(self.wheels, "psycopg2-binary", "2.9.12", "psycopg2", """
import sys
from types import SimpleNamespace
class Error(Exception): pass
sys.modules["psycopg2.extras"] = SimpleNamespace(RealDictCursor=object)
""")
        wheel(self.wheels, "python-dotenv", "1.2.1", "dotenv", "def dotenv_values(*args, **kwargs): return {}\n")
        wheel(self.wheels, "requests", "2.32.5", "requests", "")
        self.env.update(KINGDEE_METADATA_SCRIPTS=str(self.root), KINGDEE_CLI_BROWSER=sys.executable,
                        KINGDEE_CLI_SESSION_DIR=str(self.root / "empty-sessions"), KINGDEE_DEV_USERNAME="fixture")
        for label in ("dev", "prod"):
            config = {"metadataAnalyzer": {"database": {"host": f"{label}.invalid"}},
                      "meta": {"apiUrl": "https://dev.invalid/ierp", "auth": {"accountId": "7"}}}
            (self.root / f"ok-cosmic.{label}.json").write_text(json.dumps(config))
        (self.root / "cosmic-metadata-analyzer.py").write_text("""
import json
from unittest.mock import MagicMock
def validate_config(path, require_enabled):
    return json.loads(path.read_text()), []
def connect_metadata_db(config, path):
    return MagicMock()
""")
        (self.root / "nodejs").write_text("""
import json, sys
from pathlib import Path
raw = sys.stdin.read()
payload = json.loads(raw.splitlines()[0].removeprefix("const input = ").removesuffix(";"))
with Path("browser-calls").open("a") as calls:
    calls.write(json.dumps([payload["mode"], payload["context"]["operation"], payload.get("taskSpaceId")]) + "\\n")
print('DEVCLI {"step":"offline-transport-stop"}')
sys.exit(1)
""")
        result = self.cli("platform", "--env", "dev", "api-app", "show", "Demo")
        self.assertEqual(result.returncode, 1)
        self.assertIn("offline-transport-stop", result.stdout, result.stderr)
        self.assertEqual((self.root / "browser-calls").read_text().splitlines(), ['["api-app", "show", null]'])
        self.assertEqual({path.parent.name for path in self.cache.rglob("*/__init__.py")},
                         {"psycopg2", "dotenv", "requests"})
