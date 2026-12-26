import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'run_gradle_tests.py'
spec = importlib.util.spec_from_file_location('gradle_runner', SCRIPT)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class GradleSummaryTest(unittest.TestCase):
    def test_windows_wrapper_uses_batch_file_and_preserves_individual_arguments(self):
        with tempfile.TemporaryDirectory(prefix="带 空格 ") as directory:
            project = Path(directory)
            for name in ("gradlew", "gradlew.bat"):
                (project / name).touch()
            with mock.patch.object(runner.sys, "platform", "win32"):
                wrapper = runner.find_gradlew(project / "child")
                self.assertEqual(wrapper, project.resolve() / "gradlew.bat")
                command = runner.build_command(wrapper, [":app:test"], ["a.B.*"], ["--offline"])
                self.assertEqual(command[-4:], [":app:test", "--tests", "a.B.*", "--offline"])
                self.assertIn(r".\gradlew.bat", command)
                with self.assertRaises(ValueError):
                    runner.build_command(wrapper, ["test&&other"], [], [])


    @unittest.skipIf(os.name == 'nt', 'POSIX wrapper fixture')
    def test_json_is_a_single_document_and_keeps_module_outcomes_separate(self):
        with tempfile.TemporaryDirectory(prefix='gradle output ') as folder:
            root = Path(folder)
            (root / 'sub').mkdir()
            wrapper = root / 'gradlew'
            wrapper.write_text(
                '#!/bin/sh\n'
                'echo "> Task :lib:compileJava NO-SOURCE"\n'
                'echo "> Task :lib:test NO-SOURCE"\n'
                'echo "> Task :app:test UP-TO-DATE"\n'
                'echo "> Task :other:test"\n'
                'echo "test NO-SOURCE is not a task line"\n'
                'echo "> Task :failed:test FAILED"\n'
                'exit 7\n', encoding='utf-8')
            wrapper.chmod(0o755)
            run = subprocess.run([sys.executable, str(SCRIPT), '--project', str(root / 'sub'),
                                  '--json', '--task', 'test'], capture_output=True, text=True)
            self.assertEqual(run.returncode, 7)
            result = json.loads(run.stdout)
            self.assertIn('> Task :other:test', run.stderr)
            self.assertEqual(result['taskOutcomes'], {
                ':lib:compileJava': 'NO-SOURCE', ':lib:test': 'NO-SOURCE',
                ':app:test': 'UP-TO-DATE', ':failed:test': 'FAILED'})
            self.assertEqual(result['workingDirectory'], str(root.resolve()))
            self.assertFalse(result['ok'])

    def invoke(self, project, exit_code=0, dry_run=False):
        output = io.StringIO()
        argv = [str(SCRIPT), '--project', str(project), '--json']
        if dry_run:
            argv.append('--dry-run')
        with mock.patch.object(sys, 'argv', argv), contextlib.redirect_stdout(output):
            with mock.patch.object(runner.subprocess, 'run') as process:
                process.return_value.returncode = exit_code
                code = runner.main()
        return code, json.loads(output.getvalue()), process

    def test_execution_status_matches_process_result(self):
        with tempfile.TemporaryDirectory(prefix='gradle summary ') as folder:
            project = Path(folder)
            (project / 'gradlew').touch()
            for exit_code in (0, 7):
                with self.subTest(exit_code=exit_code):
                    code, result, process = self.invoke(project, exit_code)
                    self.assertEqual(exit_code, code)
                    self.assertEqual(exit_code, result['returncode'])
                    self.assertEqual(exit_code == 0, result['ok'])
                    process.assert_called_once()

    def test_dry_run_is_precheck_only(self):
        with tempfile.TemporaryDirectory(prefix='gradle summary ') as folder:
            project = Path(folder)
            (project / 'gradlew').touch()
            code, result, process = self.invoke(project, dry_run=True)
            self.assertEqual(0, code)
            self.assertTrue(result['ok'])
            self.assertTrue(result['dryRun'])
            self.assertNotIn('returncode', result)
            process.assert_not_called()

    def test_missing_wrapper_is_unsuccessful_without_execution(self):
        with tempfile.TemporaryDirectory(prefix='gradle summary ') as folder:
            with mock.patch.object(runner, 'find_gradlew', return_value=None):
                code, result, process = self.invoke(Path(folder))
            self.assertEqual(2, code)
            self.assertFalse(result['ok'])
            process.assert_not_called()


if __name__ == '__main__':
    unittest.main()
