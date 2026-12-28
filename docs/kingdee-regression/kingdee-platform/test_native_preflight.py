"""Check metadata and draft input without opening an application or a database."""
from pathlib import Path
import sys
import unittest

skills = Path(__file__).resolve().parents[3] / "skills" / "kingdee"
sys.path.insert(0, str(skills / "kingdee-platform/scripts/kingdee_dev"))
sys.path.insert(0, str(skills / "kingdee-metadata-change/scripts"))
from xml.etree import ElementTree as ET
from metadata_package_guard import formula_review
from record_sample_review import check_sample_selection
from records_data import check_value, reference_entity, normalize
from records_forms import matching_row


class NativePreflight(unittest.TestCase):
    def test_contexts_and_literals(self):
        root = ET.fromstring("""<BillEntity>
          <FormulaAction><Expression>x=IF(TRIM(a)="FAKE()",GetFieldValue('b','c','id',id),sUm(q))</Expression></FormulaAction>
          <ConditionValidation><Expression>u AND (PSEUDO(x) OR NOT (x=0))</Expression></ConditionValidation>
          <BizRule><PreCondition>Fictitious(x)</PreCondition><PreDescription>FAKE()</PreDescription></BizRule>
          <SQL><Expression>SUM(a)</Expression></SQL>
          <FormulaAction><Expression>t=OBJ.SUM(ROUND(TO_DATE('2026-01-01'),0))</Expression></FormulaAction>
          <FormulaAction><Expression>t=IsPush(a)</Expression></FormulaAction>
        </BillEntity>""")
        result = list(formula_review("demo", root, {}, {}))
        self.assertEqual([(i["context"], i["function"]) for i in result],
                         [("FormulaAction", "sUm"), ("ConditionValidation", "PSEUDO"), ("BizRule", "Fictitious")])
        self.assertEqual(len(list(formula_review("demo", root, {"BizRule": {"FICTITIOUS"}}, {}))), 2)

    def test_locale(self):
        root = ET.fromstring("<ConditionValidation><Expression>TRIM(name) = ''</Expression></ConditionValidation>")
        self.assertFalse(list(formula_review("demo", root, {}, {"name": "TextField"})))
        self.assertEqual(next(formula_review("demo", root, {}, {"name": "MuliLangTextField"}))["status"],
                         "needs-locale-review")

    def test_generated_ids_are_not_reference_ids(self):
        ref = {"id": "9007199254740993", "number": "REF-000009"}
        item = {"fields": {"name": "示例"}, "entries": {"lines": [{"fields": {"source": ref}}]}}
        check_sample_selection([item], "automatic")
        check_sample_selection([dict(item, number="MANUAL-99")], "manual")
        for bad in (dict(item, number=""), dict(item, id="9"), dict(item, billno="PREVIEW"),
                    dict(item, entries={"lines": [{"id": "9"}]})):
            with self.assertRaises(ValueError):
                check_sample_selection([bad], "automatic")
        prop = {"Name": "source", "_Type_": "RefBillProp", "BillEntityId": "origin"}
        self.assertEqual(reference_entity(prop), "origin")
        self.assertEqual(check_value(prop, ref), ref)
        self.assertEqual(normalize(prop, int(ref["id"])), ref["id"])
        grid = {"dataindex": {"origin_id": 0, "billno": 1}, "rows": [[ref["id"], ref["number"]]]}
        self.assertEqual(matching_row(grid, "origin", "billno", ref), grid["rows"][0])
        with self.assertRaises(ValueError):
            matching_row(grid, "origin", "billno", dict(ref, id="9007199254740992"))
        for invalid in (0, 9007199254740993, "0", str(2**63)):
            with self.assertRaises(ValueError):
                check_value(prop, dict(ref, id=invalid))


if __name__ == "__main__":
    unittest.main()
