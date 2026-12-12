"""Run both metadata bootstraps with real venv interpreters and no package index."""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path
from zipfile import ZipFile


KINGDEE_SKILLS = Path(__file__).resolve().parents[3]
BOOTSTRAPS = {
    "kingdee-metadata-analyzer": "KINGDEE_METADATA_ANALYZER_VENV",
    "kingdee-metadata-change": "KINGDEE_METADATA_CHANGE_VENV",
}


def python_in(root):
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def write_driver_wheel(directory):
    """Build a local driver double. It handles the search fixture without sockets."""
    info = "psycopg2_binary-0.0.1.dist-info"
    files = {
        "psycopg2.py": b'''import sys
from unittest.mock import Mock
__version__ = "0.0.1"
sql = Mock()

def connect(**kwargs):
    print("test driver: " + sys.executable, file=sys.stderr)
    if kwargs["dbname"] != "search_fixture":
        raise SystemExit(73)
    connection = Mock()
    connection.cursor.return_value.fetchall.return_value = [("id", "fixture_entity", "fixture")]
    return connection
''',
        f"{info}/METADATA": b"Metadata-Version: 2.1\nName: psycopg2-binary\nVersion: 0.0.1\n",
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    records = []
    with ZipFile(directory / "psycopg2_binary-0.0.1-py3-none-any.whl", "w") as wheel:
        for name, data in files.items():
            wheel.writestr(name, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            records.append(f"{name},sha256={digest},{len(data)}")
        records.append(f"{info}/RECORD,,")
        wheel.writestr(f"{info}/RECORD", "\n".join(records) + "\n")


class MetadataBootstrapTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("PIP_", "PYTHON", "KINGDEE_METADATA_"))
        }
        self.env.update(
            PYTHONNOUSERSITE="1",
            PYTHONDONTWRITEBYTECODE="1",
            PIP_CONFIG_FILE=os.devnull,
            PIP_NO_INDEX="1",
            PIP_NO_CACHE_DIR="1",
            KINGDEE_METADATA_ANALYZER_PIP_INDEX_URL=self.root.as_uri(),
            KINGDEE_METADATA_CHANGE_PIP_INDEX_URL=self.root.as_uri(),
        )

    def make_venv(self, root, with_driver=False):
        venv.EnvBuilder(with_pip=False, symlinks=os.name != "nt").create(root)
        python = python_in(root)
        if os.name != "nt":
            self.assertTrue(python.is_symlink(), python)
        if with_driver:
            site = subprocess.check_output(
                [str(python), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
                cwd=self.root, env=self.env, text=True,
            ).strip()
            # Only this venv can import the test module.
            (Path(site) / "psycopg2.py").write_text("", encoding="utf-8")
        return python

    def bootstrap(self, skill, current, prepared, *args):
        script = KINGDEE_SKILLS / skill / "scripts" / "bootstrap-python-env.py"
        return subprocess.run(
            [str(current), str(script), *args], cwd=self.root,
            env={**self.env, BOOTSTRAPS[skill]: str(prepared)},
            capture_output=True, text=True, timeout=60,
        )

    def test_runs_payload_in_supplied_venv(self):
        current = self.make_venv(self.root / "supplied env", with_driver=True)
        for skill in BOOTSTRAPS:
            with self.subTest(skill=skill):
                prepared = self.root / skill
                result = self.bootstrap(skill, current, prepared, "--", "-c",
                                        "import sys, psycopg2; print(sys.executable)")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(result.stdout.strip()), current)
                self.assertFalse(prepared.exists())

    def test_missing_driver_reuses_ready_fallback(self):
        current = self.make_venv(self.root / "empty env")
        for skill in BOOTSTRAPS:
            with self.subTest(skill=skill):
                prepared = self.root / skill
                expected = self.make_venv(prepared, with_driver=True)
                result = self.bootstrap(skill, current, prepared)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(result.stdout.strip()), expected)

    def test_missing_driver_creates_fallback_and_fails_offline_install(self):
        current = self.make_venv(self.root / "empty env")
        for skill in BOOTSTRAPS:
            with self.subTest(skill=skill):
                prepared = self.root / skill
                result = self.bootstrap(skill, current, prepared, "--", "-c", "print('ran payload')")
                self.assertTrue(python_in(prepared).is_file())
                self.assertEqual(result.returncode, 1)
                self.assertIn("No matching distribution found for psycopg2-binary", result.stderr)
                self.assertNotIn("ran payload", result.stdout)

    def test_fresh_install_preserves_payload_stdout(self):
        current = self.make_venv(self.root / "empty env")
        write_driver_wheel(self.root)
        self.env["PIP_FIND_LINKS"] = self.root.as_uri()
        payload = "import sys, psycopg2; print(sys.executable); print(psycopg2.__version__)"
        for skill in BOOTSTRAPS:
            with self.subTest(skill=skill):
                prepared = self.root / skill
                result = self.bootstrap(skill, current, prepared, "--", "-c", payload)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), [str(python_in(prepared)), "0.0.1"])

    def test_analyzer_repairs_missing_module_even_with_distribution_metadata(self):
        current = self.make_venv(self.root / "empty env")
        write_driver_wheel(self.root)
        self.env["PIP_FIND_LINKS"] = self.root.as_uri()
        prepared = self.root / "broken env"
        skill = "kingdee-metadata-analyzer"
        args = ("--", "-c", "import psycopg2; print(psycopg2.__file__)")
        first = self.bootstrap(skill, current, prepared, *args)
        self.assertEqual(first.returncode, 0, first.stderr)
        module = Path(first.stdout.strip())
        self.assertIn(prepared, module.parents)
        module.unlink()  # leaves the wheel's dist-info in place
        repaired = self.bootstrap(skill, current, prepared, *args)
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        self.assertEqual(first.stdout, repaired.stdout)
        del self.env["PIP_FIND_LINKS"]
        cached = self.bootstrap(skill, current, prepared, *args)
        self.assertEqual(cached.returncode, 0, cached.stderr)
        self.assertEqual(first.stdout, cached.stdout)

    def test_analyzer_preserves_non_venv_contents_and_reuses_recovery(self):
        current = self.make_venv(self.root / "empty env")
        write_driver_wheel(self.root)
        self.env["PIP_FIND_LINKS"] = self.root.as_uri()
        prepared = self.root / "custom"
        broken = python_in(prepared)
        broken.parent.mkdir(parents=True)
        broken.write_bytes(b"invalid interpreter")
        original = prepared / "keep"
        original.write_text("user data", encoding="utf-8")
        skill = "kingdee-metadata-analyzer"
        result = self.bootstrap(skill, current, prepared)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(Path(result.stdout.strip()), broken)
        self.assertEqual(broken.read_bytes(), b"invalid interpreter")
        self.assertEqual(original.read_text(encoding="utf-8"), "user data")
        del self.env["PIP_FIND_LINKS"]
        cached = self.bootstrap(skill, current, prepared)
        self.assertEqual(cached.returncode, 0, cached.stderr)
        self.assertEqual(cached.stdout, result.stdout)

    def test_existing_fallback_without_pip_repairs_itself(self):
        current = self.make_venv(self.root / "empty env")
        write_driver_wheel(self.root)
        self.env["PIP_FIND_LINKS"] = self.root.as_uri()
        for skill in BOOTSTRAPS:
            with self.subTest(skill=skill):
                prepared = self.root / skill
                expected = self.make_venv(prepared)  # EnvBuilder(with_pip=False)
                result = self.bootstrap(skill, current, prepared)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), str(expected))
                probe = subprocess.check_output(
                    [expected, "-c", "import pip, psycopg2; print(psycopg2.__version__)"],
                    cwd=self.root, env=self.env, text=True,
                )
                self.assertEqual(probe.strip(), "0.0.1")

    def test_offline_commands_do_not_prepare_a_database_driver(self):
        current = self.make_venv(self.root / "empty env")
        analyzer, change = "kingdee-metadata-analyzer", "kingdee-metadata-change"
        config = self.root / "disabled.json"
        config.write_text(json.dumps({"metadataAnalyzer": {
            "enabled": False, "database": {}, "jarLibPaths": [str(self.root)],
        }}), encoding="utf-8")
        document = self.root / "sample.xml"
        document.write_text("<EntityMetadata><Key>sample</Key></EntityMetadata>", encoding="utf-8")
        commands = [
            (analyzer, "quick-query.py", ["--help"], 0),
            (analyzer, "quick-query.py", ["sample", "--fields", "--config", config], 1),
            (analyzer, "cosmic-metadata-analyzer.py", ["check-config", "--config", config, "--json"], 0),
            (analyzer, "cosmic-metadata-analyzer.py", ["analyze", "sample", "--config", config], 1),
            (change, "metadata_author.py", ["inspect", document], 0),
            (change, "metadata_knowledge.py", ["verify-knowledge", KINGDEE_SKILLS / change / "knowledge/dev-current"], 0),
            (change, "metadata_knowledge.py", ["snapshot", "--config", config, "--environment", "dev"], 2),
        ]
        for skill, filename, args, status in commands:
            with self.subTest(skill=skill, script=filename, args=args):
                script = KINGDEE_SKILLS / skill / "scripts" / filename
                prepared = self.root / skill
                result = subprocess.run(
                    [current, script, *args], cwd=self.root, capture_output=True, text=True, timeout=60,
                    env={**self.env, BOOTSTRAPS[skill]: str(prepared)},
                )
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertFalse(prepared.exists())

    def test_direct_database_commands_prepare_the_driver_and_resume(self):
        current = self.make_venv(self.root / "empty env")
        write_driver_wheel(self.root)
        self.env["PIP_FIND_LINKS"] = self.root.as_uri()
        analyzer, change = "kingdee-metadata-analyzer", "kingdee-metadata-change"
        scripts = KINGDEE_SKILLS / analyzer / "scripts"
        database = {"host": str(self.root), "dbname": "stop_fixture", "user": "fixture", "password": "fixture"}
        metadata = {"enabled": True, "database": database, "jarLibPaths": [str(self.root)]}
        config = self.root / "ok-cosmic.dev.json"
        config.write_text(json.dumps({"metadataAnalyzer": metadata}), encoding="utf-8")
        search = self.root / "search.json"
        search.write_text(json.dumps({"metadataAnalyzer": {
            "enabled": True, "database": {**database, "dbname": "search_fixture"},
        }}), encoding="utf-8")
        login = self.root / "login.properties"
        login.write_text("accountId=fixture\n", encoding="utf-8")

        # This entry reads config.json beside scripts/. Give it a private installation.
        private_scripts = self.root / "plugin fixture" / "scripts"
        private_scripts.mkdir(parents=True)
        for name in ("analyze-plugins.py", "db_connection.py", "bootstrap-python-env.py"):
            shutil.copy2(scripts / name, private_scripts / name)
        (private_scripts.parent / "config.json").write_text(
            json.dumps({"database": {**database, "enabled": True}}), encoding="utf-8",
        )

        commands = [
            (analyzer, scripts / "quick-query.py", ["--config", search, "--search", "fixture"], 0),
            (analyzer, scripts / "cosmic-metadata-analyzer.py", ["analyze", "fixture", "--config", config], 73),
            (analyzer, scripts / "resolve-business-db.py",
             ["fixture", "--config", config, "--environment", "dev", "--login-config", login], 73),
            (analyzer, private_scripts / "analyze-plugins.py", ["fixture", "--output", self.root / "report"], 73),
            (change, KINGDEE_SKILLS / change / "scripts" / "metadata_knowledge.py",
             ["snapshot", "--config", config, "--environment", "dev", "--output", self.root / "snapshot"], 73),
        ]
        for skill, script, args, status in commands:
            with self.subTest(script=script.name):
                prepared = self.root / skill
                result = subprocess.run(
                    [current, script, *args], cwd=self.root, capture_output=True, text=True, timeout=60,
                    env={**self.env, BOOTSTRAPS[skill]: str(prepared)},
                )
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(f"test driver: {python_in(prepared)}", result.stderr)
                if script == scripts / "quick-query.py":
                    self.assertIn("fixture_entity", result.stdout)


if __name__ == "__main__":
    unittest.main()
