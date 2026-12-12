import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent


LINT = Path(__file__).resolve().parents[1] / "scripts" / "cosmic-post-lint.py"


class DataAccessGateTest(unittest.TestCase):
    def assert_gate(self, filename, source, *findings):
        source = dedent(source).strip() + "\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / filename
            path.write_text(source, encoding="utf-8")
            env = os.environ.copy()
            env.pop("OK_COSMIC_KNOWLEDGE_DB", None)
            result = subprocess.run(
                [sys.executable, str(LINT), str(path), "--json"],
                cwd=directory, env=env, capture_output=True, text=True,
            )
        self.assertTrue(result.stdout, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(1, report["summary"]["total_files"])
        expected = []
        for rule, fragment in findings:
            lines = [i for i, line in enumerate(source.splitlines(), 1) if fragment in line]
            self.assertEqual(1, len(lines), fragment)
            severity = "INFO" if rule == "DATA-EXCEPTION" else "ERROR"
            expected.append((rule, severity, lines[0]))
        actual = [
            (issue["rule_id"], issue["severity"], issue["line"])
            for issue in report["issues"]
            if issue["severity"] == "ERROR" or issue["rule_id"] == "DATA-EXCEPTION"
        ]
        self.assertCountEqual(expected, actual)
        has_errors = any(severity == "ERROR" for _, severity, _ in expected)
        self.assertEqual(1 if has_errors else 0, result.returncode, result.stderr)

    def test_java_projection_bounds_and_physical_join(self):
        self.assert_gate("Bills.java", """
            import kd.bos.orm.query.QFilter;
            import kd.bos.servicehelper.QueryServiceHelper;
            class Bills {
                Object all() {
                    final String fields = "*";
                    QFilter[] filters = new QFilter[0];
                    return QueryServiceHelper.query("demo_bill", fields, filters);
                }
                Object preview() {
                    return QueryServiceHelper.queryDataSet("preview", "demo_bill", "*", null, "id desc", 1);
                }
                Object organizations() {
                    return QueryServiceHelper.query("bos_org", "id,name", null);
                }
                QFilter project(long id) {
                    return QFilter.joinSQL("demo_bill", "inner join t_demo_bill vr on vr.fid=demo_bill.fid and vr.fproject=?", new Object[]{id});
                }
            }
        """, ("DATA-002", 'fields, filters)'), ("DATA-001", 'return QFilter.joinSQL'))

    def test_query_overloads_with_and_without_tracking_key(self):
        self.assert_gate("Projected.java", """
            import kd.bos.orm.query.QFilter;
            import kd.bos.servicehelper.QueryServiceHelper;
            class Projected {
                Object[] queryAll(QFilter[] visible, int preview) {
                    final String all = "*";
                    final int unlimited = -1;
                    return new Object[]{
                        QueryServiceHelper.query("trace-a", "bill", all, null, "id"),
                        QueryServiceHelper.query("trace-b", "bill", "*", new QFilter[0], "id", -1),
                        QueryServiceHelper.query("bill", "*", null, "id", unlimited),
                        QueryServiceHelper.query("trace-c", "bill", "*", null, "id", 5),
                        QueryServiceHelper.query("bill", "*", null, "id", preview),
                        QueryServiceHelper.query("trace-d", "bill", "*", visible, "id"),
                        QueryServiceHelper.query("bill", "id,name", null)
                    };
                }
            }
        """, ("DATA-002", '"trace-a"'), ("DATA-002", '"trace-b"'), ("DATA-002", ', unlimited)'))

    def test_physical_filter_fragments_and_quoted_values(self):
        self.assert_gate("ProjectFilter.java", """
            import kd.bos.orm.query.QFilter;
            class ProjectFilter {
                QFilter[] filters(long org) {
                    final String clause = "id in (select fid from " + "t_demo_project where forg = ?)";
                    return new QFilter[]{
                        QFilter.of(clause, org),
                        QFilter.of("name = 'from t_demo_project'"),
                        QFilter.of("name = ?", "from t_demo_project"),
                        QFilter.of("project.id = ?", org)
                    };
                }
            }
        """, ("DATA-001", 'QFilter.of(clause'))
        self.assert_gate("Filters.ts", """
            import { QFilter as F } from "@cosmic/bos-core/kd/bos/orm/query";
            export function filters(org: number) {
                const table = "tk_demo_project";
                return [
                    F.of("id in (select fid from " + table + " where forg = ?)", org),
                    F.of(`name = 'from t_demo_project'`),
                    F.of("name = ?", "from t_demo_project"),
                    F.of("project.id = ?", org)
                ];
            }
        """, ("DATA-001", 'F.of("id in'))

    def test_kingscript_physical_filters_and_literal_data(self):
        self.assert_gate("Filters.ts", """
            import { QFilter as Filter, QCP } from "@cosmic/bos-core/kd/bos/orm/query";
            export function filters(project: number) {
                // Filter.joinSQL("demo_bill", "inner join t_demo_bill vr on vr.fid=demo_bill.fid", []);
                const help = 'DB.update(route, "update t_demo_bill set fremark=?", params)';
                const label = new Filter("caption", QCP.equals, "select fid from t_demo_bill");
                const query = Filter.of(`id in (select fid from t_demo_bill where fproject=?)`, project);
                const join = Filter.joinSQL("demo_bill", "inner join t_demo_bill vr on vr.fid=demo_bill.fid and vr.fproject=?", [project]);
                return [help, label, query, join];
            }
        """, ("DATA-001", 'const query ='), ("DATA-001", 'const join ='))

    def test_literal_oql_and_registered_recursive_query_pass(self):
        self.assert_gate("Totals.java", """
            import kd.bos.db.DB;
            import kd.bos.db.DBRoute;
            import kd.bos.orm.ORM;
            class Totals {
                Object totals(long org) {
                    String oql = "select owner.id, sum(totalamount) from demo_bill " +
                            "where org.id = ? group by owner.id";
                    return ORM.create().queryDataSet("totals", oql, new Object[]{org});
                }
                Object descendants(DBRoute route, long root, long org) {
                    String sql = "with recursive chain(id) as (" +
                            "select fid from t_demo_node where fid=? and forg=? " +
                            "union all select n.fid from t_demo_node n join chain c on n.fparent=c.id where n.forg=?) " +
                            "select id from chain";
                    return DB.queryDataSet("descendants", route, sql,
                            new Object[]{root, org, org}); // cosmic-db-exception: 固定层数实体关联无法覆盖任意深度 | 递归分支按父键展开至叶节点，两部分均绑定授权组织
                }
            }
        """, ("DATA-EXCEPTION", 'return DB.queryDataSet'))

    def test_exception_only_applies_to_the_registered_call(self):
        self.assert_gate("Scoped.java", """
            import kd.bos.db.DB;
            import kd.bos.db.DBRoute;
            import kd.bos.servicehelper.QueryServiceHelper;
            class Scoped {
                Object read(DBRoute route, String recursiveSql, Object[] keys) {
                    DB.update(route, "update t_demo_bill set fflag=1 where fid=?", keys); return DB.queryDataSet("tree", route, recursiveSql, keys); // cosmic-db-exception: 实体路径只有固定深度 | 目录递归按父键展开到叶节点
                }
                Object all() {
                    return QueryServiceHelper.query("demo_bill", "*", null); // cosmic-db-exception: 实体路径只有固定深度 | 目录递归按父键展开到叶节点
                }
                Object unbound(DBRoute route, String root) {
                    String sql = "select fid from t_demo_node where fid=" + root;
                    return DB.queryDataSet("unbound", route, sql);
                }
            }
        """, ("DATA-001", 'DB.update(route'), ("DATA-EXCEPTION", 'DB.queryDataSet("tree"'),
            ("DATA-002", 'return QueryServiceHelper'), ("STYLE-011", 'String sql ='),
            ("DATA-001", 'DB.queryDataSet("unbound"'))

    def test_java_batch_load_and_save_with_row_calls_inside_the_batch(self):
        self.assert_gate("Remarks.java", """
            import java.util.List;
            import kd.bos.dataentity.entity.DynamicObject;
            import kd.bos.orm.query.QCP;
            import kd.bos.orm.query.QFilter;
            import kd.bos.servicehelper.BusinessDataServiceHelper;
            import kd.bos.servicehelper.operation.SaveServiceHelper;
            class Remarks {
                void update(List<Long> ids, String remark) {
                    for (int start = 0; start < ids.size(); start += 64) {
                        List<Long> window = ids.subList(start, Math.min(ids.size(), start + 64));
                        QFilter[] filters = new QFilter("id", QCP.in, window).toArray();
                        DynamicObject[] bills = BusinessDataServiceHelper.load("demo_bill", "id,remark", filters);
                        for (DynamicObject bill : bills) {
                            bill.set("remark", remark);
                        }
                        SaveServiceHelper.save(bills);
                        for (Long id : window) {
                            DynamicObject bill = BusinessDataServiceHelper.loadSingle(id, "demo_bill");
                            SaveServiceHelper.save(new DynamicObject[]{bill});
                        }
                    }
                }
            }
        """, ("STYLE-015", 'loadSingle(id'), ("STYLE-015", 'save(new DynamicObject'))

    def test_kingscript_sliced_batches_and_row_callback(self):
        self.assert_gate("Rows.ts", """
            import { DynamicObject } from "@cosmic/bos-core/kd/bos/dataentity/entity";
            import { QCP, QFilter } from "@cosmic/bos-core/kd/bos/orm/query";
            import { QueryServiceHelper } from "@cosmic/bos-core/kd/bos/servicehelper";
            import { SaveServiceHelper } from "@cosmic/bos-core/kd/bos/servicehelper/operation";
            export function saveChanges(bills: DynamicObject[]) {
                for (let start = 0; start < bills.length; start += 64) {
                    SaveServiceHelper.save(bills.slice(start, start + 64));
                }
            }
            export function visible(ids: number[]) {
                return ids.map(id => QueryServiceHelper.exists("demo_bill", [new QFilter("id", QCP.equals, id)]));
            }
        """, ("STYLE-015", 'return ids.map'))

    def test_java_scoped_reads_and_writes_are_per_row_not_per_batch(self):
        self.assert_gate("ScopedRows.java", """
            import java.util.*;
            import kd.bos.dataentity.metadata.dynamicobject.DynamicObjectType;
            import kd.bos.orm.query.QCP;
            import kd.bos.orm.query.QFilter;
            import kd.bos.servicehelper.BusinessDataServiceHelper;
            import kd.bos.servicehelper.QueryServiceHelper;
            import kd.bos.servicehelper.operation.DeleteServiceHelper;
            import static kd.bos.servicehelper.QueryServiceHelper.queryByDate;
            class ScopedRows {
                void run(List<Long> ids, DynamicObjectType type, Date asOf, Map<String, Object> options) {
                    for (Long id : ids) {
                        QFilter[] key = new QFilter("id", QCP.equals, id).toArray();
                        queryByDate("bill", "id", key, asOf);
                        QueryServiceHelper.queryWithPermAndBdCtrl("bill", "id", key, null, "view", options);
                        QueryServiceHelper.queryCountWithPermAndBdCtrl("bill", "id", key, "view", options);
                        QueryServiceHelper.getAllBillNo(id.toString(), 2);
                        BusinessDataServiceHelper.loadHead(id, type);
                        BusinessDataServiceHelper.loadWithPermission("bill", "id", key, null, 1, "view");
                        BusinessDataServiceHelper.loadRefence(new Object[]{id}, type);
                        BusinessDataServiceHelper.delete(type, new Object[]{id});
                        DeleteServiceHelper.delete("bill", key);
                    }
                    for (int i = 0; i < ids.size(); i += 64) {
                        List<Long> chunk = ids.subList(i, Math.min(i + 64, ids.size()));
                        QFilter[] filters = new QFilter("id", QCP.in, chunk).toArray();
                        BusinessDataServiceHelper.loadWithPermission("bill", "id", filters, null, -1, "view");
                        QueryServiceHelper.queryPrimaryKeys("bill", filters, "id asc", 64);
                        DeleteServiceHelper.delete("bill", filters);
                    }
                }
            }
        """, *(("STYLE-015", marker) for marker in (
            'queryByDate("bill"', 'queryWithPermAndBdCtrl(', 'queryCountWithPermAndBdCtrl(',
            'getAllBillNo(', 'loadHead(', 'key, null, 1, "view"', 'loadRefence(',
            'BusinessDataServiceHelper.delete(', 'DeleteServiceHelper.delete("bill", key)')))

    def test_java_primary_key_pages_must_use_and_advance_their_own_cursor(self):
        self.assert_gate("KeyPages.java", """
            import java.util.List;
            import kd.bos.orm.query.QCP;
            import kd.bos.orm.query.QFilter;
            import kd.bos.servicehelper.QueryServiceHelper;
            class KeyPages {
                void read(QFilter[] unrelated) {
                    Object cursor = 0L;
                    while (true) {
                        QFilter[] filter = new QFilter("id", QCP.large_than, cursor).toArray();
                        List<Object> page = QueryServiceHelper.queryPrimaryKeys("bill", filter, "id asc", 64);
                        if (page.isEmpty()) break;
                        cursor = page.get(page.size() - 1);
                        List<Object> repeated = QueryServiceHelper.queryPrimaryKeys("bill", unrelated, "id asc", 64);
                        List<Object> stale = QueryServiceHelper.queryPrimaryKeys("bill", filter, "id asc", 64);
                    }
                    for (Object key : QueryServiceHelper.queryPrimaryKeys("bill", unrelated, "id", 8)) {
                        QueryServiceHelper.queryPrimaryKeys("items", new QFilter("parent", QCP.equals, key).toArray(), "id", 5);
                    }
                }
            }
        """, ("STYLE-015", 'repeated ='), ("STYLE-015", 'stale ='), ("STYLE-015", '"items"'))

    def test_java_iterator_callbacks_and_one_shot_optional(self):
        self.assert_gate("RowVisits.java", """
            import java.util.List;
            import java.util.Optional;
            import kd.bos.servicehelper.QueryServiceHelper;
            class RowVisits {
                void visit(List<Long> ids, Long selected) {
                    ids.iterator().forEachRemaining(id -> QueryServiceHelper.exists("bill", id));
                    ids.stream().forEachOrdered(id -> QueryServiceHelper.exists("bill", id));
                    Optional.ofNullable(selected).map(id -> QueryServiceHelper.exists("bill", id));
                    for (Long row : ids) {
                        Optional.ofNullable(row).map(id -> QueryServiceHelper.exists("bill", id));
                    }
                }
            }
        """, ("STYLE-015", 'forEachRemaining('), ("STYLE-015", 'forEachOrdered('),
            ("STYLE-015", 'ofNullable(row)'))

    def test_kingscript_aliases_do_not_capture_unrelated_helpers(self):
        self.assert_gate("Scoped.ts", """
            import { QueryServiceHelper as Queries } from "@cosmic/bos-core/kd/bos/servicehelper";
            import { QueryServiceHelper } from "./local";
            export function matches(keys: string[]) {
                keys.forEach(key => {
                    Queries.queryPrimaryKeys("bill", byKey(key), "id", 1);
                    QueryServiceHelper.queryPrimaryKeys(key);
                    // Queries.queryByDate("bill", "id", byKey(key), date);
                });
            }
        """, ("STYLE-015", 'Queries.queryPrimaryKeys('))


if __name__ == "__main__":
    unittest.main()
