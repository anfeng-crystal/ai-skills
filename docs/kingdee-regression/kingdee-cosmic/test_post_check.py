import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-cosmic")
POST_CHECK = SKILL_ROOT / "scripts" / "cosmic-post-check.py"
ASSETS = SKILL_ROOT / "assets"


class PostCheckSubprocessTest(unittest.TestCase):
    def run_post_check(self, target: Path, *args: str, env=None):
        process_env = os.environ.copy()
        process_env.pop("OK_COSMIC_KNOWLEDGE_DB", None)
        if env:
            process_env.update(env)
        return subprocess.run(
            [sys.executable, str(POST_CHECK), str(target), *args],
            check=False,
            capture_output=True,
            text=True,
            env=process_env,
        )

    def test_require_gradle_disallows_unnoticed_fallback(self):
        with tempfile.TemporaryDirectory() as temp:
            lone = Path(temp) / "Standalone.java"
            lone.write_text("class Standalone {}", encoding="utf-8")
            missing = self.run_post_check(lone, "--json", "--require-gradle")
            self.assertNotEqual(missing.returncode, 0)
            self.assertEqual(json.loads(missing.stdout)["post_check"]["stage"], "gradle_project")
            target = Path(temp) / "app" / "Test.java"
            target.parent.mkdir()
            target.write_text("class Test {}", encoding="utf-8")
            (target.parent / "build.gradle").touch()
            (target.parent / "settings.gradle").touch()
            invalid = self.run_post_check(target, "--json", "--require-gradle", env={"JAVA_HOME": str(Path(temp) / "no-jdk")})
            self.assertNotEqual(invalid.returncode, 0)
            self.assertEqual(json.loads(invalid.stdout)["post_check"]["stage"], "gradle_jdk")

    def make_gradle_project(self, base: Path, source: str, gradle_exit: int = 0):
        project = base / "fake gradle project"
        target = project / "app" / "src" / "main" / "java" / "Demo.java"
        target.parent.mkdir(parents=True)
        target.write_text(source, encoding="utf-8")
        (project / "build.gradle").write_text("", encoding="utf-8")
        (project / "settings.gradle").write_text(
            "include 'app'\n", encoding="utf-8"
        )
        (project / "gradle.properties").write_text(
            "sourceCompatibility=1.8\n", encoding="utf-8"
        )

        gradlew = project / "gradlew"
        gradlew.write_text(
            "#!/bin/sh\n"
            "printf '%s\\n' \"$@\" > gradle-invocation.txt\n"
            f"exit {gradle_exit}\n",
            encoding="utf-8",
        )
        gradlew.chmod(0o644)

        java_home = base / "fake jdk"
        java_home.mkdir()
        (java_home / "release").write_text(
            'JAVA_VERSION="1.8.0_402"\n', encoding="utf-8"
        )
        return project, target, gradlew, java_home

    @unittest.skipIf(sys.platform == "win32", "POSIX wrapper fixture")
    def test_explicit_gradle_request_verifies_selected_task(self):
        with tempfile.TemporaryDirectory() as temp:
            project, target, wrapper, home = self.make_gradle_project(Path(temp), "public class Demo {}")
            props = project / "gradle" / "wrapper" / "gradle-wrapper.properties"
            props.parent.mkdir(parents=True, exist_ok=True)
            props.write_text("distributionUrl=gradle-7.6.3-bin.zip\n", encoding="utf-8")
            (project / "gradle.properties").write_text("", encoding="utf-8")
            cases = [(":app:compileJava", True), (":app:compileJava UP-TO-DATE", True),
                     (":app:compileJava FROM-CACHE", True), (":app:compileJava NO-SOURCE", False),
                     (":app:compileJava SKIPPED", False), (":other:compileJava", False)]
            for message, expected in cases:
                with self.subTest(message=message):
                    wrapper.write_text("#!/bin/sh\necho '> Task " + message + "'\n", encoding="utf-8")
                    result = self.run_post_check(target, "--require-gradle", "--json", env={"JAVA_HOME": str(home)})
                    self.assertEqual(result.returncode == 0, expected, result.stderr)
                    if not expected:
                        self.assertEqual(json.loads(result.stdout)["post_check"]["stage"], "gradle_task")

    def test_json_stdout_is_standalone_without_gradle(self):
        with tempfile.TemporaryDirectory(prefix="cosmic post check ") as temp_name:
            target = Path(temp_name) / "Demo.java"
            target.write_text("public class Demo {}\n", encoding="utf-8")

            process = self.run_post_check(target, "--json")

            report = json.loads(process.stdout)
            self.assertEqual(0, process.returncode, process.stderr)
            self.assertTrue(report["summary"]["passed"])
            self.assertNotIn("使用 post-lint", process.stdout)
            self.assertIn("使用 post-lint", process.stderr)

    def test_gradle_success_continues_lint_and_preserves_wrapper_mode(self):
        source = """\
public class Demo {
    void readMetadata() {
        int t_meta_forbidden = 1;
    }
}
"""
        with tempfile.TemporaryDirectory(prefix="cosmic post check ") as temp_name:
            project, target, gradlew, java_home = self.make_gradle_project(
                Path(temp_name), source
            )
            before_mode = stat.S_IMODE(gradlew.stat().st_mode)

            process = self.run_post_check(
                target, "--json", env={"JAVA_HOME": str(java_home)}
            )

            report = json.loads(process.stdout)
            invocation = (project / "gradle-invocation.txt").read_text(
                encoding="utf-8"
            )
            self.assertEqual(1, process.returncode)
            self.assertFalse(report["summary"]["passed"])
            self.assertIn("SCENE-009", {i["rule_id"] for i in report["issues"]})
            self.assertIn(":app:compileJava", invocation)
            self.assertIn("--console=plain", invocation)
            self.assertEqual(before_mode, stat.S_IMODE(gradlew.stat().st_mode))
            self.assertEqual(0o644, stat.S_IMODE(gradlew.stat().st_mode))

    def test_gradle_failure_returns_json_and_skips_lint(self):
        with tempfile.TemporaryDirectory(prefix="cosmic post check ") as temp_name:
            _, target, _, java_home = self.make_gradle_project(
                Path(temp_name), "public class Demo {}\n", gradle_exit=7
            )

            process = self.run_post_check(
                target, "--json", env={"JAVA_HOME": str(java_home)}
            )

            report = json.loads(process.stdout)
            self.assertEqual(7, process.returncode)
            self.assertFalse(report["summary"]["passed"])
            self.assertEqual("gradle", report["post_check"]["stage"])
            self.assertNotIn("使用 post-lint", process.stderr)

    def test_ast_scene_checks_work_through_installed_tree_sitter_api(self):
        source = """\
public class Demo extends AbstractFormPlugin implements ClickListener {
    @Override
    public void registerListener() {
        super.registerListener();
    }

    @Override
    public void afterBindData() {
    }
}
"""
        with tempfile.TemporaryDirectory(prefix="cosmic post check ") as temp_name:
            target = Path(temp_name) / "Demo.java"
            target.write_text(source, encoding="utf-8")

            process = self.run_post_check(target, "--json")

            report = json.loads(process.stdout)
            rule_ids = {issue["rule_id"] for issue in report["issues"]}
            self.assertEqual(0, process.returncode, process.stderr)
            self.assertIn("SCENE-005", rule_ids)
            self.assertIn("SCENE-011", rule_ids)

    def test_static_review_separates_forwarding_and_state_from_real_work(self):
        source = """class Form {
    // 跨实例共享的待处理数量。
    static int hidden;

    // 单次导出上限。
    final static int LIMIT = 10;
    static int forward(int id) {
        return Other.load(id);
    }
    static void pass(int a, int b) {
        Other.send(a, b);
    }
    static int adapted(int id) {
        return Other.load(id + 1);
    }
    static void swapped(int a, int b) {
        Other.send(b, a);
    }
    static void clear() {
        return;
    }
    static boolean valid(String s) {
        return s != null && !s.isEmpty();
    }
    void callback(int id) {
        Other.load(id);
    }
    static class ExportJob {
        // 当前导出行。
        public int row;

        // 导出总行数。
        public int total;
    }
    static class Validator {
        // 本次校验的调用次数。
        private int invocation;

        // 需要校验的行号。
        final int index = 1;
        boolean test(int row) {
            return row == index;
        }
    }
    class Local {
        // 实例内计数。
        public int count;
    }
    static boolean included(int key) {
        return Allowed.values(1, 2).contains(key);
    }
    static long operator() {
        return Context.current().userId();
    }
    static int value(Object key) {
        return key.hashCode();
    }
}
"""
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "Form.java"
            target.write_text(source, encoding="utf-8")
            result = subprocess.run([sys.executable, str(SKILL_ROOT / "scripts/cosmic-post-lint.py"), str(target), "--json", "--strict"],
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr + result.stdout)
            findings = [(i["rule_id"], i["line"], i["severity"]) for i in json.loads(result.stdout)["issues"]
                        if i["rule_id"] in {"STYLE-033", "STYLE-034"}]

            def line(fragment):
                return next(n for n, text in enumerate(source.splitlines(), 1) if fragment in text)

            self.assertEqual([("STYLE-033", line("forward(int"), "WARNING"),
                              ("STYLE-033", line("pass(int"), "WARNING"),
                              ("STYLE-034", line("int hidden;"), "WARNING"),
                              ("STYLE-034", line("int row;"), "WARNING")], sorted(findings))
            self.assertIn(f"{line('int row;')}, {line('int total;')}", result.stdout)

    def test_java_imports_are_checked_in_code_only(self):
        source = """
import java.util.Date;
import static java.util.Collections.emptyList;
class Demo {
    String name = "kd.example.FullyQualified";
    // kd.bos.orm.query.QFilter
    java.sql.Date other;
    void onEvent(
            kd.bos.form.control.events.BaseDataColumnDependFieldSetEvent e) {
        java.util.List<java.math.BigDecimal> values = emptyList();
        use(kd.bos.orm.query.QCP.equals, java.time.YearMonth.now());
        if (e instanceof a.b.Outer.Inner) use((a.b.Outer.Inner) e);
    }
}
"""
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "Demo.java"
            target.write_text(source, encoding="utf-8")
            check = [sys.executable, str(SKILL_ROOT / "scripts/cosmic-post-lint.py"), str(target), "--json"]
            result = subprocess.run(check, capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn("STYLE-030", result.stdout)
            check.append("--strict")
            result = subprocess.run(check, capture_output=True, text=True)
            self.assertEqual(1, result.returncode, result.stderr)
            issues = json.loads(result.stdout)["issues"]
            self.assertEqual([9, 10, 10, 11, 11, 12, 12], [
                i["line"] for i in issues if i["rule_id"] == "STYLE-030"])
            clean = """package org.example;
import kd.bos.form.control.events.BaseDataColumnDependFieldSetEvent;
import static com.acme.TeamData.*;
import java.util.Date;
class Demo {
    // 与已导入日期类型同名的数据库日期。
    java.sql.Date other;

    // 注册配置中使用的类名。
    String fqcn = "kd.example.FullyQualified";
    /* kd.bos.SomeType */
    static final class Input {
        // 尚未校验的输入值。
        String value;
    }
    static boolean valid(String n) {
        return n.matches("[0-9]+");
    }
    void edit(String n, String a, String b) {
        if (n.matches("[0-9]+")) use(n);
        if (a.matches("x+") && b.matches("x+")) use(a, b);
    }
    void onEvent(BaseDataColumnDependFieldSetEvent e, Bean obj) {
        use(obj.col.Status, Outer.Inner.class, Col.TYPE);
        new PushArgs();
        new DrawArgs();
        AttachmentServiceHelper.load();
        OperationServiceHelper.save(row);
        row.get("a.b.c");
    }
}
"""
            target.write_text(clean, encoding="utf-8")
            result = subprocess.run(check, capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr + result.stdout)
            issues = json.loads(result.stdout)["issues"]
            self.assertEqual(["STYLE-031", "STYLE-032", "STYLE-034"], [
                i["rule_id"] for i in issues if i["rule_id"].startswith("STYLE-03")])
            hints = [i["fix_hint"] for i in issues if i["rule_id"] in {
                "STYLE-003", "STYLE-004", "STYLE-005", "STYLE-006", "STYLE-007"}]
            self.assertEqual(5, len(hints))
            self.assertNotRegex(" ".join(hints), "OpUtils|OperateChain|BotpUtils|AttachmentUtils|DynamicObjectUtils")

    def test_bundled_assets_have_no_error_level_findings(self):
        process = self.run_post_check(ASSETS, "--json", "--strict")

        report = json.loads(process.stdout)
        self.assertEqual(0, process.returncode, process.stderr)
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(0, report["summary"]["errors"])

    def check_form_event(self, event: str, body: str):
        source = (
            "public class Demo extends AbstractFormPlugin {\n"
            "    @Override\n"
            f"    public void {event}(EventObject e) {{\n"
            f"        super.{event}(e);\n"
            f"        {body}\n"
            "    }\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory(prefix="cosmic bind event ") as temp_name:
            target = Path(temp_name) / "Demo.java"
            target.write_text(source, encoding="utf-8")
            process = self.run_post_check(target, "--json")
            return process, json.loads(process.stdout)

    def test_before_bind_value_change_warns_without_blocking(self):
        process, report = self.check_form_event(
            "beforeBindData", 'getModel().setValue("amount", 1);'
        )

        issues = [i for i in report["issues"] if i["rule_id"] == "SCENE-008"]
        self.assertEqual(0, process.returncode, process.stderr)
        self.assertTrue(report["summary"]["passed"])
        self.assertEqual(["WARNING"], [i["severity"] for i in issues])

    def test_after_bind_value_change_still_blocks(self):
        process, report = self.check_form_event(
            "afterBindData", 'getModel().setValue("amount", 1);'
        )

        issues = [i for i in report["issues"] if i["rule_id"] == "SCENE-008"]
        self.assertEqual(1, process.returncode, process.stderr)
        self.assertFalse(report["summary"]["passed"])
        self.assertEqual(["ERROR"], [i["severity"] for i in issues])

    def test_before_bind_view_property_does_not_report_data_mutation(self):
        process, report = self.check_form_event(
            "beforeBindData", 'getView().getControl("amount").setPrecision(2);'
        )

        self.assertEqual(0, process.returncode, process.stderr)
        self.assertNotIn("SCENE-008", {i["rule_id"] for i in report["issues"]})

    def test_after_create_explicit_calculation_does_not_report_bind_mutation(self):
        process, report = self.check_form_event(
            "afterCreateNewData",
            'int initialAmount = 2 * 3;\n        getModel().setValue("amount", initialAmount);',
        )

        self.assertEqual(0, process.returncode, process.stderr)
        self.assertNotIn("SCENE-008", {i["rule_id"] for i in report["issues"]})

    def test_algo_context_owns_dataset_lifecycle_but_unscoped_dataset_fails(self):
        safe_source = """\
public class Demo {
    void scoped() {
        try (AlgoContext ignored = Algo.newContext()) {
            DataSet ds = loadDataSet();
            mayFail();
        }
    }
}
"""
        unsafe_source = """\
public class Demo {
    void leaking() {
        DataSet ds = loadDataSet();
        mayFail();
    }
}
"""
        with tempfile.TemporaryDirectory(prefix="cosmic dataset context ") as temp_name:
            safe_target = Path(temp_name) / "Safe.java"
            unsafe_target = Path(temp_name) / "Unsafe.java"
            safe_target.write_text(safe_source, encoding="utf-8")
            unsafe_target.write_text(unsafe_source, encoding="utf-8")

            safe_process = self.run_post_check(safe_target, "--json")
            unsafe_process = self.run_post_check(unsafe_target, "--json")

            safe_report = json.loads(safe_process.stdout)
            unsafe_report = json.loads(unsafe_process.stdout)
            self.assertEqual(0, safe_process.returncode, safe_process.stderr)
            self.assertNotIn(
                "RESOURCE-004", {i["rule_id"] for i in safe_report["issues"]}
            )
            self.assertEqual(1, unsafe_process.returncode)
            self.assertIn(
                "RESOURCE-004", {i["rule_id"] for i in unsafe_report["issues"]}
            )

    def test_iteration_source_is_loaded_once_but_nested_queries_repeat(self):
        source = """\
class Demo {
    void check() {
        for (DynamicObject ref : BusinessDataServiceHelper.load(
                "refs", "id", filters)) { consume(ref); }
        for (DynamicObject ref : QueryServiceHelper
                .query("refs", "id", filters)) {
            consume(ref);
        }
        for (DynamicObject row : rows) {
            for (DynamicObject ref : BusinessDataServiceHelper.load("refs", "id", filters)) {}
            QueryServiceHelper.query("refs", "id", filters);
        }
        for (Object r : QueryServiceHelper.query("x")) { QueryServiceHelper.query("y"); }
        rows.forEach(r -> {
            for (Object item : QueryServiceHelper.query("z")) {}
        });
    }
}
"""
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "Demo.java"
            target.write_text(source, encoding="utf-8")
            proc = self.run_post_check(target, "--json")
            self.assertEqual(1, proc.returncode, proc.stderr)
            issues = json.loads(proc.stdout)["issues"]
            self.assertEqual([10, 11, 13, 15], [
                issue["line"] for issue in issues if issue["rule_id"] == "STYLE-015"
            ])

    def test_chunking_an_accumulated_filter_does_not_bound_the_statement(self):
        source = """import kd.bos.orm.query.QFilter;
class Example {
    void build(List<Long> ids) {
        QFilter combined = initial();
        for (int i = 0; i < ids.size(); i += STEP) {
            List<Long> part = ids.subList(i, Math.min(i + STEP, ids.size()));
            combined = combined.or(in("id", part));
            QFilter local = initial();
            local = local.or(in("id", part));
            run(local);
        }
        for (List<Long> batch : partition(ids, STEP)) {
            combined = combined.or(new QFilter("id", QCP.in, batch));
            run(new QFilter("id", QCP.in, batch));
        }
        combined = combined.or(eq("active", true));
        // combined = combined.or(in("id", batch));
    }
}"""
        with tempfile.TemporaryDirectory() as folder:
            java = Path(folder) / "Example.java"
            for owner, expected in (("kd.bos.orm.query.QFilter", [7, 13]), ("demo.other.QFilter", [])):
                java.write_text(source.replace("kd.bos.orm.query.QFilter", owner), encoding="utf-8")
                result = self.run_post_check(java, "--json")
                self.assertEqual(0, result.returncode, result.stderr)
                findings = [x for x in json.loads(result.stdout)["issues"] if x["rule_id"] == "DATA-003"]
                self.assertEqual(expected, [x["line"] for x in findings])
                self.assertTrue(all(x["severity"] == "WARNING" for x in findings))

    def test_statement_peaks_are_independent_of_elapsed_time_and_result_equality(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            java = root / "Demo.java"
            java.write_text("class Demo {}", encoding="utf-8")
            limits = {"ksql_length": 90, "length": 120, "parameters": 4, "value_length": 16}
            def record(name, maximum, bounds):
                context = {"environment": "fixture", "scope": "same", "dataset": "snapshot"}
                if bounds != "omit":
                    context["sql_limits"] = bounds
                (root / (name + ".csv")).write_text("id,value\n1,ok\n", encoding="utf-8")
                case = {"metric": "elapsed_ms", "samples": [90 if name == "before" else 10],
                        "result": name + ".csv"}
                if maximum is not None:
                    case["sql_max"] = maximum
                path = root / (name + ".json")
                path.write_text(json.dumps({"context": context, "scenarios": {"page": case}}), encoding="utf-8")
                return str(path)

            def compare(before, after, peak, code):
                process = self.run_post_check(java, "--json", "--compare-performance",
                                              record("before", None, before), record("after", peak, after))
                self.assertEqual(code, process.returncode, process.stdout)
                return [issue["message"] for issue in json.loads(process.stdout)["issues"]
                        if issue["rule_id"] == "PERF-001"]

            for empty in ("omit", None, {}):
                self.assertFalse(compare("omit", empty, None, 0))
            self.assertFalse(compare(limits, limits, limits, 0))
            self.assertFalse(compare({"length": 120}, {"length": 120}, {"length": 115}, 0))
            self.assertFalse(compare({"ksql_length": 90}, {"ksql_length": 90}, {"ksql_length": 90}, 0))
            self.assertIn("ksql_length", compare(limits, limits, {"length": 100, "parameters": 3, "value_length": 8}, 1)[0])
            for key, limit in limits.items():
                errors = compare(limits, limits, {**limits, key: limit + 1}, 1)
                self.assertEqual(1, len(errors))
                self.assertIn(key, errors[0])
            for missing in (None, {}, {"length": True}, {"length": -1}, {"length": "120"}):
                self.assertTrue(compare(limits, limits, missing, 1))
            for invalid in (0, [], {"length": 0}, {"parameters": False}, {"unknown": 1}):
                self.assertTrue(compare(invalid, invalid, None, 1))
            self.assertTrue(compare(limits, None, None, 1))

    def test_keyset_page_query_is_allowed_but_uncursored_loop_query_fails(self):
        safe_source = """\
public class Demo {
    void scan(int pageSize) {
        if (pageSize <= 0) {
            return;
        }
        long lastId = 0L;
        while (true) {
            QFilter filter = new QFilter("status", QCP.equals, "A")
                    .and("id", QCP.large_than, lastId);
            DynamicObjectCollection page = QueryServiceHelper.query(
                    "sample", "id", filter.toArray(), "id asc", pageSize);
            if (page.isEmpty()) {
                break;
            }
            lastId = page.get(page.size() - 1).getLong("id");
        }
    }
}
"""
        unguarded_source = safe_source.replace(
            "        if (pageSize <= 0) {\n"
            "            return;\n"
            "        }\n",
            "",
        )
        unsafe_source = """\
public class Demo {
    void scan(int pageSize) {
        while (true) {
            DynamicObjectCollection page = QueryServiceHelper.query(
                    "sample", "id", null, "id asc", pageSize);
            if (page.isEmpty()) {
                break;
            }
        }
    }
}
"""
        with tempfile.TemporaryDirectory(prefix="cosmic keyset query ") as temp_name:
            safe_target = Path(temp_name) / "Safe.java"
            unguarded_target = Path(temp_name) / "Unguarded.java"
            unsafe_target = Path(temp_name) / "Unsafe.java"
            safe_target.write_text(safe_source, encoding="utf-8")
            unguarded_target.write_text(unguarded_source, encoding="utf-8")
            unsafe_target.write_text(unsafe_source, encoding="utf-8")

            inclusive = Path(temp_name) / "Inclusive.java"
            inclusive.write_text(safe_source.replace("QCP.large_than", "QCP.large_equals"), encoding="utf-8")
            inclusive_process = self.run_post_check(inclusive, "--json")
            self.assertIn(
                "STYLE-015", {i["rule_id"] for i in json.loads(inclusive_process.stdout)["issues"]}
            )

            safe_process = self.run_post_check(safe_target, "--json")
            unguarded_process = self.run_post_check(unguarded_target, "--json")
            unsafe_process = self.run_post_check(unsafe_target, "--json")

            safe_report = json.loads(safe_process.stdout)
            unguarded_report = json.loads(unguarded_process.stdout)
            unsafe_report = json.loads(unsafe_process.stdout)
            self.assertEqual(0, safe_process.returncode, safe_process.stderr)
            self.assertNotIn(
                "STYLE-015", {i["rule_id"] for i in safe_report["issues"]}
            )
            self.assertEqual(1, unguarded_process.returncode)
            self.assertIn(
                "STYLE-015", {i["rule_id"] for i in unguarded_report["issues"]}
            )
            self.assertEqual(1, unsafe_process.returncode)
            self.assertIn(
                "STYLE-015", {i["rule_id"] for i in unsafe_report["issues"]}
            )


if __name__ == "__main__":
    unittest.main()
