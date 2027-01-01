import importlib.util
import io
import json
import subprocess
import sys
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = load("cosmic-post-lint")
post = load("cosmic-post-check")


class JavaDeliveryTest(unittest.TestCase):
    def check(self, source, strict=True):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Demo.java"
            path.write_text(source, encoding="utf-8")
            return {i.rule_id: i.severity for i in lint.check_file(str(path), strict)
                    if i.rule_id in lint.STRICT_ERRORS}

    def test_compact_declarations_and_body(self):
        source = """class Demo {
    static final String TITLE = "title", NAME = "name";
    boolean changing;
    void run() { start(); stop(); }
}"""
        self.assertEqual({f"STYLE-0{i}" for i in range(35, 40)}, set(self.check(source)))
        self.assertEqual({lint.Severity.ERROR}, set(self.check(source).values()))
        self.assertEqual({lint.Severity.WARNING}, set(self.check(source, False).values()))

    def test_documented_fields_and_multiline_method(self):
        self.assertEqual({}, self.check("""class Demo {
    /** 选人时携带的项目和单位。 */
    private String[] carry = {"project", "unit"};

    // 新建时显示的标题。
    @Deprecated
    String title = "a,b;";

    void run() {
        for (int i = 0; i < 2; i++) {
            call(i, title);
        }
    }
}"""))

    def test_nested_and_interface_fields(self):
        for note in ("", "/** */", "// NAME", "// TODO"):
            with self.subTest(note=note):
                self.assertIn("STYLE-036", self.check(
                    "class Demo { interface Keys {\n" + note + "\nString NAME = \"abc\";\n} }"))
        self.assertIn("STYLE-036", self.check(
            "class Demo {\n/** 项目。 */\nint project; // 旧字段\nint unit;\n}"))

    def test_javac_paths_and_categories(self):
        root = Path.cwd().resolve()
        for flag in ("deprecation", "removal"):
            line = f"src/a/Demo.java:12: 警告: [{flag}] old()"
            self.assertEqual(("", [line], 0), post.split_diagnostics(line, root, {root / "src/a/Demo.java"}))
            self.assertEqual(("", [], 1), post.split_diagnostics(line, root, {root / "src/b/Demo.java"}))
        other = "Demo.java:1: warning: [try] resource"
        self.assertEqual((other, [], 0), post.split_diagnostics(other, root, set()))

    def test_constructor_switch_and_method_boundaries(self):
        self.assertIn("STYLE-039", self.check("class Demo { Demo() {\n a(); b();\n}\n}"))
        self.assertIn("STYLE-039", self.check(
            "class Demo { void f(int i) {\n switch(i){ case 1: a(); break; }\n}\n}"))
        self.assertIn("STYLE-038", self.check("class Demo { void f() {\n run();\n} void g() {}\n}"))
        self.assertEqual({}, self.check("class Demo { Demo() {}\nvoid f() {}\n}"))

    def test_field_purpose_and_trailing_comment(self):
        self.assertIn("STYLE-036", self.check('class Demo {\n// row_id\nString KEY = "row_id";\n}'))
        for gap, expected in [("", {"STYLE-037"}), ("\n", set())]:
            source = "class Demo {\n// 入场日期\nint start; // 来源\n" + gap + "// 退场日期\nint end;\n}"
            self.assertEqual(expected, set(self.check(source)))

    def test_diagnostic_suppression_is_not_a_fix(self):
        for annotation in ('@SuppressWarnings("deprecation")',
                           '@java.lang.SuppressWarnings(value={"unchecked", "removal"})'):
            self.assertIn("STYLE-040", self.check("class Demo { " + annotation + " void f() {} }"))
        self.assertEqual({}, self.check(
            'class Demo { @SuppressWarnings("unchecked") void f() {} // @SuppressWarnings("removal")\n}'))

    def test_compact_diagnostics_keep_errors_and_other_warnings(self):
        warning = "two words/A.java:3: warning: [deprecation] old()"
        other = "B.java:6: warning: [unchecked] cast"
        out = warning + "\n old();\n ^\n" + other + "\nfailed"
        kept, found, count = post.split_diagnostics(out, Path.cwd(), {Path.cwd().resolve() / "two words/A.java"})
        self.assertEqual(([warning], 0), (found, count))
        self.assertEqual(other + "\nfailed", kept.strip())

    def test_diagnostic_must_actually_run(self):
        main = "> Task :app:compileJava UP-TO-DATE"
        task = "> Task :app:cosmicCheckJava"
        marker = "COSMIC_DEPRECATION :app:cosmicCheckJava 1"
        with TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()):
            root = Path(tmp).resolve()
            for state in (" UP-TO-DATE", " FROM-CACHE", " SKIPPED", " NO-SOURCE", "", " missing"):
                output = f"{main}\n{task}{state}\n" + (marker if state else "")
                result = subprocess.CompletedProcess([], 0, output)
                buf = io.StringIO()
                with self.subTest(state=state), patch.object(post.subprocess, "run", return_value=result), \
                        redirect_stdout(buf), self.assertRaises(SystemExit):
                    post.run_gradle(root, "app", tmp, json_mode=True, targets=[root / "Demo.java"])
                self.assertEqual("deprecation", json.loads(buf.getvalue())["post_check"]["stage"])

    def test_deprecation_scope_rejects_directories_missing_files_and_mixed_modules(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build.gradle").touch()
            (root / "settings.gradle").write_text("include ':a', ':b'")
            paths = [root / folder / "Demo.java" for folder in ("a", "b")]
            for path in paths:
                path.parent.mkdir()
                path.touch()
            for args in ([root], [root / "Missing.java"], [paths[0], root], paths, []):
                buf = io.StringIO()
                argv = ["check", *map(str, args), "--check-deprecation", "--json"]
                with self.subTest(args=args), patch.object(sys, "argv", argv), \
                        patch.object(post, "gradle_launcher", return_value=""), \
                        patch.object(post, "run_gradle") as run, redirect_stdout(buf), self.assertRaises(SystemExit):
                    post.main()
                run.assert_not_called()
                self.assertEqual("scope", json.loads(buf.getvalue())["post_check"]["stage"])

    def test_baseline_options_reject_missing_empty_and_conflicting_values(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Demo.java"
            path.touch()
            for options in (["--baseline"], ["--baseline", ""], ["--save-baseline", ""],
                            ["--baseline", "a", "--save-baseline", "b"], ["--save-baseline", str(path)]):
                buf = io.StringIO()
                argv = ["check", str(path), "--json", *options]
                with self.subTest(options=options), patch.object(sys, "argv", argv), \
                        redirect_stdout(buf), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    post.main()
                self.assertFalse(json.loads(buf.getvalue())["summary"]["passed"])

    def test_explicit_list_excludes_legacy_peer_and_deduplicates(self):
        with TemporaryDirectory() as tmp:
            first, second, untouched = [Path(tmp) / (s + ".java") for s in ("A", "B", "C")]
            first.write_text("class A {}")
            second.write_text("class B {}")
            untouched.write_text("class C { int a,b; }")
            args = [str(first), str(second), str(first), "--strict", "--json"]
            result = post.collect_lint(args)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(2, json.loads(result.stdout)["summary"]["total_files"])

    def test_delta_distinguishes_shifted_findings_from_new_and_repeated_ones(self):
        from lint.java_delta import compare, snapshot

        with TemporaryDirectory() as tmp:
            path = (Path(tmp) / "Demo.java").resolve()
            path.write_text("class Demo {\n    int x;\n}")

            def issue(line, rule):
                return dict(file=str(path), line=line, rule_id=rule, severity="ERROR", message=rule)

            original = snapshot([path], [issue(2, "STYLE-036")], "8")
            path.write_text("class Demo {\n    int y;\n    int x;\n}")
            issues = [issue(2, "STYLE-036"), issue(3, "STYLE-036"), issue(3, "STYLE-037"), issue(3, "STYLE-036")]
            current = snapshot([path], issues, "8")
            added, kept = compare(original, current, issues)
            self.assertEqual([issues[1]], kept)
            self.assertEqual([issues[0], *issues[2:]], added)
            with self.assertRaises(ValueError):
                compare(original, snapshot([path], issues, "17"), issues)

    def test_deprecation_baseline_keeps_old_calls_and_blocks_new_ones(self):
        from lint.java_delta import report_delta

        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "Demo.java"
            baseline = root / "before.json"
            path.write_text("class Demo {\n    void f() {\n        call();\n    }\n}")
            result = subprocess.CompletedProcess([], 0, '{"summary":{"total_files":1},"issues":[]}')
            evidence = dict(root=root, compiler="8", warnings=["Demo.java:3: warning: [deprecation] call()"])
            buf = io.StringIO()
            with redirect_stdout(io.StringIO()):
                self.assertEqual(0, report_delta(result, [path], evidence, str(baseline), None, False))
                with self.assertRaises(FileExistsError):
                    report_delta(result, [path], evidence, str(baseline), None, False)
                self.assertEqual(0, report_delta(result, [path], evidence, None, baseline, False))
            self.assertNotIn("call()", baseline.read_text())
            path.write_text(path.read_text().replace("call();", "call();\n        call();"))
            evidence["warnings"].append("Demo.java:4: warning: [deprecation] call()")
            with redirect_stdout(buf):
                self.assertEqual(1, report_delta(result, [path], evidence, None, baseline, True))
            report = json.loads(buf.getvalue())
            self.assertEqual([4], [i["line"] for i in report["issues"]])
            self.assertEqual([3], [i["line"] for i in report["existing"]])

    def test_delta_matches_group_members_instead_of_absolute_line_numbers(self):
        from lint.java_delta import compare, snapshot

        with TemporaryDirectory() as tmp:
            path = (Path(tmp) / "Demo.java").resolve()
            for rule in ("STYLE-032", "STYLE-034"):
                def group(rows):
                    return dict(file=str(path), line=2, rule_id=rule, severity="WARNING",
                                message="组合诊断，行号 " + rows)

                path.write_text("class Demo {\n    static int x;\n    static int y;\n}")
                original = snapshot([path], [group("2, 3")], "8")
                path.write_text("class Demo {\n    static int x;\n\n    static int y;\n}")
                issues = [group("2, 4")]
                self.assertEqual(([], issues), compare(original, snapshot([path], issues, "8"), issues))
                path.write_text("class Demo {\n    static int x;\n\n    static int z;\n}")
                self.assertEqual((issues, []), compare(original, snapshot([path], issues, "8"), issues))
                for rows in ("2", "2, 3, 4"):
                    issues = [group(rows)]
                    self.assertEqual((issues, []), compare(original, snapshot([path], issues, "8"), issues))

    def test_delta_reviews_only_a_single_variable_change_at_the_same_deprecated_call(self):
        from lint.java_delta import compare, snapshot

        with TemporaryDirectory() as tmp:
            path = (Path(tmp) / "Demo.java").resolve()
            old = "    Data result = Helper.read(source, filter);"
            new = old.replace("filter", "criteria")
            warning = dict(file=str(path), line=3, rule_id="deprecation", severity="ERROR",
                           message="read(Source,Filter) in Helper has been deprecated")

            def save(lines, issues):
                path.write_text("class Demo {\n  void load() {\n" + lines + "\n  }\n}")
                return snapshot([path], issues, "8")

            original = save(old, [warning])
            self.assertNotIn("Helper", json.dumps(original))
            added, kept = compare(original, save(new, [warning]), [warning])
            self.assertEqual([], added)
            self.assertIn("review", kept[0])
            for line, issue in (
                (new.replace("result", "other"), warning),
                (new.replace("Helper", "Other"), warning),
                (new.replace("source", "other"), warning),
                (new.replace("criteria", "getFilter()"), warning),
                (new, dict(warning, message="read(Source,Object) in Helper has been deprecated")),
                (new, dict(warning, rule_id="removal")),
            ):
                with self.subTest(line=line, issue=issue):
                    self.assertEqual(([issue], []), compare(original, save(line, [issue]), [issue]))
            both = [warning, dict(warning, line=4)]
            self.assertEqual(([both[1]], [warning]), compare(original, save(old + "\n" + new, both), both))
            removal = [dict(warning, rule_id="removal")]
            self.assertEqual((removal, []), compare(save(old, removal), save(new, removal), removal))

    def test_multiline_gradle_includes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "settings.gradle").write_text(
                "include ':first',\n ':business'\nproject(':business').projectDir = file('code/app')\n")
            self.assertEqual("business", post.find_module(root, str(root / "code/app/src"), post.parse_modules(root)))
