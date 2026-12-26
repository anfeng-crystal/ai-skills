"""Both original command names and direct CLI modules use the installed platform."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class CommandCompatibility(unittest.TestCase):
    def test_same_help_diagnostics_and_production_guard_before_any_io(self):
        cases = {
            "platform": [("--help",), ("metadata", "import", "--help"),
                         ("--env", "prod", "schedule-detect", "example"), ("not-a-command",)],
            "menu": [("--help",), ("form", "--env", "prod", "--refresh"), ("--unknown",)],
        }
        with tempfile.TemporaryDirectory(prefix="project space ") as work:
            def invoke(folder, name, args):
                command = ROOT / folder / "scripts" / f"kingdee-{name}.py"
                env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "LANG") if key in os.environ}
                env.update(KINGDEE_PROJECT_ROOT=work, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", HOME=work)
                result = subprocess.run([sys.executable, "-S", str(command), *args], cwd=work,
                                        env=env, capture_output=True, timeout=20)
                return result.returncode, result.stdout, result.stderr

            for name, groups in cases.items():
                for args in groups:
                    expected = invoke("kingdee-platform", name, args)
                    self.assertEqual(expected[0] == 0, "--help" in args, expected)
                    for alias in (name, "dev" if name == "platform" else "dev-menu"):
                        with self.subTest(alias=alias, args=args):
                            self.assertEqual(invoke("kingdee-testing", alias, args), expected)
            self.assertEqual(list(Path(work).iterdir()), [])

    def test_imported_entry_uses_platform_resources_and_module_globals(self):
        for name in ("kingdee-platform.py", "kingdee-menu.py"):
            script = ROOT / "kingdee-testing" / "scripts" / name
            spec = importlib.util.spec_from_file_location("compat_entry", script)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertIs(module.main.__globals__, vars(module))
            self.assertEqual(Path(module.__file__), ROOT / "kingdee-platform" / "scripts" / name)
            if name == "kingdee-menu.py":
                self.assertTrue(module.BROWSER_SCRIPT.is_file())
