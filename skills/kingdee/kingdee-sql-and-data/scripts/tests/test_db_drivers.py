"""Exercise driver resolution with an offline wheel and no database."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import kingdee_db_drivers as drivers
from ksql_generate import db_connector


class DriverTests(unittest.TestCase):
    def test_generator_selects_only_requested_driver_and_never_retries_connect(self):
        common = dict(user="tester", password="unused")
        server = dict(common, port=1234, database="sample")
        for db, module, options in (
            ("pg", "psycopg2", dict(server, host="test.invalid")),
            ("mysql", "pymysql", dict(server, host="test.invalid", charset="utf8mb4")),
            ("oracle", "oracledb", dict(common, dsn="test.invalid:1234/sample")),
            ("mssql", "pymssql", dict(server, server="test.invalid", charset="utf8")),
        ):
            with self.subTest(db=db), patch.object(db_connector, "load_driver") as load:
                config = db_connector.DBConfig("test.invalid", 1234, "sample", "tester", "unused", db)
                load.return_value.connect.side_effect = ConnectionError("offline")
                with self.assertRaises(ConnectionError):
                    db_connector.get_connection(config)
                load.assert_called_once_with(module)
                load.return_value.connect.assert_called_once_with(**options)

    def test_existing_driver_unknown_module_and_missing_subdependency_do_not_install(self):
        with patch.object(drivers, "_cache_root") as cache, patch.object(drivers, "import_module") as resolve:
            self.assertIs(drivers.load_driver("pymysql"), resolve.return_value)
            with self.assertRaisesRegex(RuntimeError, "不支持"):
                drivers.load_driver("os")
            resolve.assert_called_once_with("pymysql")
            resolve.return_value = object()
            with self.assertRaisesRegex(RuntimeError, "无法准备 pymssql"):
                drivers.load_driver("pymssql")
            resolve.side_effect = ModuleNotFoundError("private-path", name="missing_extension")
            with self.assertRaisesRegex(RuntimeError, "无法准备 oracledb") as error:
                drivers.load_driver("oracledb")
            self.assertNotIn("private-path", str(error.exception))
            cache.assert_not_called()


class OfflineDriverTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.cache = self.root / "driver cache"
        self.wheels = self.root / "private-index"
        self.wheels.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON", "KINGDEE_"))}
        self.env.update(KINGDEE_SQL_CACHE_DIR=str(self.cache), PIP_NO_INDEX="1", PIP_CONFIG_FILE=os.devnull,
                        PIP_FIND_LINKS=self.wheels.as_uri(), PIP_TARGET=str(self.root / "unexpected"))

    def make_wheel(self):
        stem = "psycopg2_binary-2.9.12"
        info = stem + ".dist-info"
        with ZipFile(self.wheels / f"{stem}-py3-none-any.whl", "w") as archive:
            archive.writestr("psycopg2/__init__.py", "def connect(): return 'offline'\n")
            archive.writestr(f"{info}/METADATA", "Metadata-Version: 2.1\nName: psycopg2-binary\nVersion: 2.9.12\n")
            archive.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            archive.writestr(f"{info}/RECORD", "".join(name + ",,\n" for name in archive.namelist()))

    def invoke(self):
        code = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from kingdee_db_drivers import load_driver
with Path('attempts').open('a') as stream:
    stream.write('1')
try:
    driver = load_driver('psycopg2')
except RuntimeError as error:
    sys.exit(str(error))
assert driver is load_driver('psycopg2')
print(driver.connect())
"""
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-c", code, str(SCRIPTS)],
                              cwd=self.root, env=self.env, capture_output=True, text=True, timeout=90)

    def test_concurrent_first_use_offline_reuse_and_corrupt_cache_repair(self):
        self.make_wheel()
        with ThreadPoolExecutor(2) as pool:
            first = [pool.submit(self.invoke) for _ in range(2)]
            for future in first:
                result = future.result()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "offline")
        self.assertEqual((self.root / "attempts").read_text(), "11")
        self.assertFalse((self.root / "unexpected").exists())
        self.assertEqual(len(list(self.cache.rglob("*.dist-info"))), 1)
        driver, = self.cache.rglob("psycopg2/__init__.py")
        self.env.pop("PIP_FIND_LINKS")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.env["PIP_FIND_LINKS"] = self.wheels.as_uri()
        driver.write_text("import missing_extension\n")
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        driver.unlink()
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(driver.is_file())

    def test_unavailable_driver_redacts_pip_errors_and_does_not_replay(self):
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("无法准备 psycopg2-binary", result.stderr)
        self.assertNotIn("private-index", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual((self.root / "attempts").read_text(), "1")
