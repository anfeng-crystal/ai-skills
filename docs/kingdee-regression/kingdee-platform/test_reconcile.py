"""Exercise the independent query and comparison without a platform session."""
from argparse import ArgumentParser
from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str((Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee_dev"))
import reconcile
from reconcile_query import prepare


def config():
    return {
        "env": "dev", "route": "operations", "base": {"table": "main.source", "filters": [
            {"field": "org", "op": "eq", "value": "O1"},
            {"field": "day", "op": "between", "value": ["2026-01-01", "2026-01-31"]},
        ]}, "joins": [
            {"alias": "master", "table": "main.product", "kind": "inner", "cardinality": "one",
             "on": {"product": "number"}},
            {"alias": "transfer", "table": "main.transfers", "kind": "left", "cardinality": "many",
             "on": {"id": "source_id"}, "filters": [{"field": "approved", "op": "eq", "value": 1}],
             "aggregate": {"qty": {"op": "sum", "field": "quantity"}}},
            {"alias": "returning", "table": "main.returns", "kind": "left", "cardinality": "many",
             "on": {"id": "source_id"}, "aggregate": {"qty": {"op": "sum", "field": "quantity"}}},
        ], "groupBy": {"product": "master.number"}, "measures": {
            "issued": {"op": "sum", "field": "base.quantity", "zero": True},
            "transferred": {"op": "sum", "field": "transfer.qty", "zero": True},
            "returned": {"op": "sum", "field": "returning.qty", "zero": True},
        }, "limit": 100, "actual": {
            "rowsPath": ["data", "items"],
            "columns": {"product": "code", "issued": "iss", "transferred": "tran", "returned": "ret"},
            "require": [{"path": ["status"], "equals": True}, {"path": ["scope", "org"], "equals": "O1"}],
        },
    }


class SQLiteDialect:
    def __init__(self, source):
        self.cursor = source.cursor()

    def execute(self, sql, params=None):
        if sql.startswith("SET TRANSACTION ISOLATION LEVEL "):
            return
        return self.cursor.execute(sql.replace("%s", "?"), params or ())

    def __getattr__(self, name):
        return getattr(self.cursor, name)


class ReconcileTest(unittest.TestCase):
    expected = [{"product": "P1", "issued": 9, "transferred": 3, "returned": 5},
                {"product": "P2", "issued": 1, "transferred": 0, "returned": 0}]

    def setUp(self):
        self.source = sqlite3.connect(":memory:")
        self.addCleanup(self.source.close)
        self.source.row_factory = sqlite3.Row
        self.source.executescript("""
            CREATE TABLE source(id INT, day TEXT, org TEXT, product TEXT, quantity INT);
            CREATE TABLE product(number TEXT);
            CREATE TABLE transfers(source_id INT, quantity INT, approved INT);
            CREATE TABLE returns(source_id INT, quantity INT);
            INSERT INTO source VALUES (1,'2026-01-01','O1','P1',6), (2,'2026-01-31','O1','P1',3),
                (3,'2026-01-31','O1','P2',1), (4,'2026-02-01','O1','P1',100),
                (5,'2026-01-02','O2','P1',200);
            INSERT INTO product VALUES ('P1'), ('P2'), ('P3'), ('P3');
            INSERT INTO transfers VALUES (1,1,1), (1,2,1), (1,77,0), (5,89,1);
            INSERT INTO returns VALUES (1,2), (1,2), (2,1), (4,55);
        """)
        self.cfg = config()
        self.cursor = SQLiteDialect(self.source)

    def test_date_scope_and_each_child_preaggregates(self):
        self.assertEqual(self.expected, reconcile.select_rows(self.cursor, prepare(self.cfg)))

    def test_empty_scope(self):
        self.cfg["base"]["filters"].append({"field": "id", "op": "in", "value": []})
        compiled = prepare(self.cfg)
        self.assertEqual([], reconcile.select_rows(self.cursor, compiled))
        self.assertEqual([], reconcile.differences([], [], compiled))

    def test_duplicate_join_keys_rejected_on_each_side(self):
        with self.subTest("lookup has duplicate scoped row"):
            self.source.execute("INSERT INTO product VALUES ('P1')")
            with self.assertRaisesRegex(ValueError, "master.*重复键"):
                reconcile.select_rows(self.cursor, prepare(self.cfg))
            self.source.execute("DELETE FROM product WHERE rowid = (SELECT max(rowid) FROM product)")
        with self.subTest("source grain would multiply child sum"):
            self.source.execute("INSERT INTO source SELECT * FROM source WHERE id=1")
            with self.assertRaisesRegex(ValueError, "transfer.*重复键"):
                reconcile.select_rows(self.cursor, prepare(self.cfg))

    def test_before_after_report_match_and_nonmatching_termination(self):
        self.source.execute("UPDATE source SET quantity=7 WHERE id=1")
        parsed = ArgumentParser()
        reconcile.add_reconcile_command(parsed.add_subparsers(dest="command"))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected_file = root / "contract.json"
            expected_file.write_text(json.dumps(self.cfg), encoding="utf-8")
            actual_file = root / "report.json"
            actual = {"status": True, "scope": {"org": "O1"}, "data": {"items": [
                {"code": "P2", "iss": 1, "tran": 0, "ret": 0},
                {"code": "P1", "iss": "10.00", "tran": 3, "ret": 5},
            ]}}
            actual_file.write_text(json.dumps(actual), encoding="utf-8")
            before_file = root / "before.json"
            before_file.write_text(json.dumps({"contractId": reconcile.contract_id(self.cfg), "env": "dev",
                                                "expected": self.expected}), encoding="utf-8")
            args = parsed.parse_args(["reconcile", "run", "--contract", str(expected_file),
                                      "--actual", str(actual_file), "--before", str(before_file)])
            with patch.object(reconcile.environment, "selected", "dev"), patch.object(
                    reconcile.database, "route_database", return_value="operations_dev") as route, patch.object(
                    reconcile.database, "cursor", return_value=nullcontext(self.cursor)) as db, redirect_stdout(StringIO()) as output:
                self.assertEqual(0, reconcile.run_reconcile(args))
                receipt = json.loads(output.getvalue())
                self.assertTrue(receipt["matches"])
                self.assertEqual({"issued": {"expected": "9", "actual": "10"}},
                                 receipt["changesSinceBefore"][0]["values"])
                route.assert_called_once_with("operations")
                db.assert_called_once_with("operations_dev")
                actual["data"]["items"][0]["ret"] = None
                actual_file.write_text(json.dumps(actual), encoding="utf-8")
                output.truncate(0)
                output.seek(0)
                self.assertEqual(1, reconcile.run_reconcile(args))
                self.assertEqual({"returned": {"expected": "0", "actual": None}},
                                 json.loads(output.getvalue())["differences"][0]["values"])

    def test_check_environment_and_report_status_before_connecting(self):
        compiled = prepare(self.cfg)
        with self.assertRaisesRegex(ValueError, "状态或查询范围"):
            reconcile.actual_rows({"status": True, "scope": {"org": "O2"}}, self.cfg["actual"], compiled)
        with tempfile.TemporaryDirectory() as temp:
            expected_file = Path(temp) / "dev.json"
            expected_file.write_text(json.dumps(self.cfg), encoding="utf-8")
            with patch.object(reconcile.environment, "selected", "prod"), patch.object(reconcile.database, "cursor") as db:
                params = type("Args", (), {"contract": expected_file, "actual": None, "before": None})
                with self.assertRaisesRegex(ValueError, "环境与 CLI 选择不一致"):
                    reconcile.run_reconcile(params)
                db.assert_not_called()

    def test_report_pagination_must_cover_total(self):
        cfg = deepcopy(self.cfg["actual"])
        cfg["totalPath"] = ["data", "totalCount"]
        report = {"status": True, "scope": {"org": "O1"}, "data": {"totalCount": 1, "items": []}}
        with self.assertRaisesRegex(ValueError, "补齐分页"):
            reconcile.actual_rows(report, cfg, prepare(self.cfg))
        report["data"]["totalCount"] = 0
        self.assertEqual([], reconcile.actual_rows(report, cfg, prepare(self.cfg)))

    def test_identifiers_limits_and_unknown_config(self):
        self.cfg["base"]["table"] = "main.source; delete"
        with self.assertRaisesRegex(ValueError, "SQL 标识"):
            prepare(self.cfg)
        self.cfg = config()
        self.cfg["limit"] = 1
        with self.assertRaisesRegex(ValueError, "超过行数上限"):
            reconcile.select_rows(self.cursor, prepare(self.cfg))
        wrong = deepcopy(self.cfg)
        wrong["joins"][1]["on"]["id"] = ["x"]
        with self.assertRaisesRegex(ValueError, "SQL 标识"):
            prepare(wrong)


if __name__ == "__main__":
    unittest.main()
