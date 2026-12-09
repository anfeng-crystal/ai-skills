"""Run real Java inputs in paths with spaces, including failures that must reach the caller."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/run_offline_java.py"


@unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "requires a JDK")
class OfflineJavaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="offline java ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def execute(self, body, *options):
        source = self.root / "Check.java"
        source.write_text("public class Check {public static void main(String[] args) {" + body + "}}",
                          encoding="utf-8")
        return subprocess.run([sys.executable, SCRIPT, "--classpath", self.root, "--main", "Check",
                               *options, source], cwd=self.root, text=True, capture_output=True)

    def test_compiled_business_method_and_assertions(self):
        src = self.root / "Prices.java"
        src.write_text("public class Prices {static int net(int value) {return value - 1;}}")
        subprocess.run(["javac", "-d", self.root, src], check=True)
        ok = self.execute('assert Prices.net(10) == 9; System.out.println("executed");')
        self.assertEqual(0, ok.returncode, ok.stderr)
        self.assertIn("executed", ok.stdout)
        bad = self.execute('assert Prices.net(10) == 10 : "stale result";')
        self.assertNotEqual(0, bad.returncode)
        self.assertIn("stale result", bad.stderr)
        self.assertFalse((self.root / "Check.class").exists())

    def test_compile_error_does_not_run_an_old_test(self):
        result = self.execute("missingMethod();")
        self.assertNotEqual(0, result.returncode)
        self.assertIn("missingMethod", result.stderr)

    def test_stalled_jvm_fails_even_in_baseline(self):
        for opts in ([], ["--before-classpath", self.root, "--expect-assertion", "old"]):
            result = self.execute('while (true) { }', "--timeout", "1", *opts)
            self.assertEqual(124, result.returncode, result.stderr)
            self.assertIn("timed out", result.stderr)
        self.assertNotEqual(0, self.execute("", "--timeout", "0").returncode)

    def test_same_assertion_must_fail_before_and_pass_after(self):
        old = self.root / "before"
        old.mkdir()
        source = self.root / "Price.java"
        for folder, value in ((old, 10), (self.root, 9)):
            source.write_text("class Price { static int net() { return %d; } }" % value)
            subprocess.run(["javac", "-d", folder, source], check=True)
        options = ["--before-classpath", old, "--expect-assertion", "discount"]
        check = 'assert Price.net() == 9 : "discount";'
        ok = self.execute(check, *options)
        self.assertEqual(0, ok.returncode, ok.stderr)
        self.assertIn("failed as expected", ok.stdout)
        for body in ('assert Price.net() > 0;', 'assert false : "other";',
                     'throw new IllegalStateException("discount");', 'assert false : "discount";'):
            result = self.execute(body, *options)
            self.assertNotEqual(0, result.returncode, body)
        self.assertNotEqual(0, self.execute(check, "--before-classpath", old).returncode)

    def test_list_libraries_follows_classpath_links_without_running_code(self):
        libs = self.root / "libraries"
        libs.mkdir()
        for name in ("mockito-inline-4.jar", "byte-buddy-agent-1.jar", "business.jar"):
            (libs / name).touch()
        link = self.root / "sdk"
        try:
            link.symlink_to(libs, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        cp = os.pathsep.join(["sdk/*", "sdk/mockito-inline-4.jar"])
        cmd = [sys.executable, SCRIPT, "--list-libs", "--classpath", cp]
        result = subprocess.run(cmd, cwd=self.root, text=True, capture_output=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(["byte-buddy-agent-1.jar", "mockito-inline-4.jar"],
                         [Path(s).name for s in result.stdout.splitlines()])
        invalid = subprocess.run(cmd + ["--main", "Check", "Check.java"], cwd=self.root,
                                 text=True, capture_output=True)
        self.assertNotEqual(0, invalid.returncode)
        self.assertIn("does not run tests", invalid.stderr)

    @unittest.skipUnless(shutil.which("jar"), "requires the JDK jar tool")
    def test_agent_is_explicit_and_only_in_the_test_jvm(self):
        src = self.root / "Agent.java"
        src.write_text('public class Agent { public static void premain(String args) {'
                       'System.setProperty("agent.loaded", "true"); }}')
        subprocess.run(["javac", "-d", self.root, src], check=True)
        (self.root / "manifest").write_text("Premain-Class: Agent\n")
        subprocess.run(["jar", "cfm", "agent.jar", "manifest", "Agent.class"], cwd=self.root, check=True)
        enabled = self.execute('assert Boolean.getBoolean("agent.loaded");', "--agent", self.root / "agent.jar")
        self.assertEqual(0, enabled.returncode, enabled.stderr)
        disabled = self.execute('assert !Boolean.getBoolean("agent.loaded");')
        self.assertEqual(0, disabled.returncode, disabled.stderr)

    def test_log_isolation_is_explicit_and_confined_to_test(self):
        api = self.root / "Log.java"
        api.write_text("package kd.bos.logging; public interface Log {void warn(String s); boolean isWarnEnabled();}")
        factory = self.root / "LogFactory.java"
        factory.write_text("package kd.bos.logging; public class LogFactory {"
                           "public static Log getLog(Class<?> c) {throw new IllegalStateException(\"offline\");}}")
        subprocess.run(["javac", "-d", self.root, api, factory], check=True)
        call = "kd.bos.logging.Log log = kd.bos.logging.LogFactory.getLog(Check.class);"
        result = self.execute(call + 'assert log.isWarnEnabled(); log.warn("x"); '
                              'assert kd.bos.logging.LogFactory.warnings == 1;', "--isolate-log")
        self.assertEqual(0, result.returncode, result.stderr)
        original = self.execute(call)
        self.assertNotEqual(0, original.returncode)
        self.assertIn("IllegalStateException: offline", original.stderr)
