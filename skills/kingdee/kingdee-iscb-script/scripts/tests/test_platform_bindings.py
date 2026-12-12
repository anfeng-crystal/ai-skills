"""Contract-only checks. None of these snippets contact a database."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from iscb_skill_validator import check_script


class LiteralBindingsTest(unittest.TestCase):
    def diagnostics(self, script):
        report = check_script(script, "platform")
        self.assertNotIn("private_sample", json.dumps(report))
        return [f["code"] for f in report["findings"] if f["code"].startswith("sql-bind-")]

    def test_ragged_row_is_not_a_valid_batch(self):
        script = 'execute_batch($tar, "insert into t values (?,?)", [[1, "private_sample"], [2]], [BIGINT, VARCHAR]);'
        self.assertEqual(["sql-bind-width"], self.diagnostics(script))

    def test_flat_batch_and_direct_query_result(self):
        for expr in ["[1, 2]", '[{"id":1}]', 'query_list($src, "select id from t")']:
            with self.subTest(expr=expr):
                self.assertEqual(["sql-bind-batch"], self.diagnostics(
                    f'execute_batch($tar, "insert into t values (?)", {expr}, [BIGINT]);'))

    def test_quoted_type_and_missing_bound_value(self):
        self.assertEqual(["sql-bind-type"], self.diagnostics(
            'query_row($src, "select id from t where id=?", [1], ["BIGINT"]);'))
        self.assertEqual(["sql-bind-width"], self.diagnostics(
            'query_list2($src, "select id from t where id=?", [], [BIGINT]);'))

    def test_nested_calls_literals_and_comments(self):
        self.assertEqual([], self.diagnostics(
            """execute_batch($tar, "insert into t values ('?', ?, ?)", [
                  [L(1), "x,y"], // [,]
                  [L(2), String.format("a,b", "b")]], [BIGINT, VARCHAR]);"""))
        self.assertEqual([], self.diagnostics(
            """query_row2($src, "select '?' from t where id=?", [L(1)]);"""))

    def test_dynamic_inputs_and_local_functions_are_not_guessed(self):
        for script in [
            'execute_batch($tar, template, [a,b], types);',
            'query_list($src, "select id from t" + suffix, values, [BIGINT]);',
            'execute_batch($tar, "insert into t values (?, ?)", rows, types);',
            'function execute_batch(a,b,c,d) { return c; } execute_batch(1,"?",[1],[]);',
            'helper.query_row($src, "select ?", [], []);',
            'var s = "query_list(cn, sql, [], [])"; // execute_batch(cn, a, [], [])',
            'query_row($src, "select a from t where data ? \'field\'", [], []);',
            'query_list($src, "select x from t where id=?", [1], null);',
        ]:
            with self.subTest(script=script):
                self.assertEqual([], self.diagnostics(script))

    def test_cli_nonzero_reports_line_not_values(self):
        proc = subprocess.run([sys.executable, str(SCRIPTS / "iscb_skill_validator.py"),
                              "check-script", "--stdin", "--mode", "platform", "--format", "json"],
                              input='// test\nexecute_update($tar, "update t set a=? where id=?", ["private_sample"], [VARCHAR]);',
                              text=True, capture_output=True)
        self.assertNotEqual(0, proc.returncode)
        self.assertNotIn("private_sample", proc.stdout + proc.stderr)
        matches = [f for f in json.loads(proc.stdout)["findings"] if f["code"] == "sql-bind-width"]
        self.assertEqual(["script:2"], [f["location"] for f in matches])


    def test_non_value_question_mark_and_omitted_values(self):
        for script in ['query_row($src,"select [a?] from t where id=?",[1],[BIGINT]);',
                       'query_list($src, "select * from tab");',
                       'query_row($src, stmt);',
                       'query_row($src, "select * from t where json_col ? ?", [key], [VARCHAR]);']:
            with self.subTest(script=script):
                self.assertEqual([], self.diagnostics(script))
        self.assertEqual(["sql-bind-width"], self.diagnostics(
            'query_row($src,"select id from t where id=?");'))

    def test_question_mark_inside_literal_does_not_hide_a_missing_value(self):
        self.assertEqual(["sql-bind-width"], self.diagnostics(
            """query_row($src, "select '?' from t where id=?", [], []);"""))

    def test_batch_required_object_rejected_and_type_must_not_be_text(self):
        for script in ['execute_batch($tar, "insert into t values (?)");',
                       'execute_batch($tar, "insert into t values (?)", {"id":1}, [BIGINT]);',
                       'execute_batch($tar, stmt, 7);']:
            with self.subTest(script=script):
                self.assertEqual(["sql-bind-batch"], self.diagnostics(script))
        self.assertEqual(["sql-bind-type"], self.diagnostics(
            'execute_update($tar, "update t set a=?", [1], ["DECIMAL(10,2)"]);'))


if __name__ == "__main__":
    unittest.main()
