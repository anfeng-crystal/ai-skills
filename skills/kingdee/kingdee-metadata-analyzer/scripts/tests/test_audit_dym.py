"""Black-box checks using synthetic ordinary page exports, without project config."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "audit_dym.py"


def export(*units):
    return ('<DeployMetadata xmlns="urn:example"><Version>7</Version><DesignMetas>'
            + "".join(units) + '</DesignMetas></DeployMetadata>').encode()


def unit(kind, name="demo", audit="", inner="", identity="unit-A"):
    return (f'<Design{kind}Meta><Number>{name}</Number><Id>{identity}</Id><Version>5</Version>'
            f'{audit}<DataXml><{kind}Metadata>{inner}</{kind}Metadata></DataXml></Design{kind}Meta>')


class DymAuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def compare(self, before, after, expected=0):
        left, right = self.root / "old.dym", self.root / "renamed.dym"
        left.write_bytes(before)
        right.write_bytes(after)
        result = subprocess.run([sys.executable, "-I", "-S", SCRIPT, left, right],
                                cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn(str(self.root), result.stderr + result.stdout)
        self.assertNotIn("private-user", result.stderr + result.stdout)
        self.assertNotIn("private-body", result.stderr + result.stdout)
        self.assertEqual({left: before, right: after}, {f: f.read_bytes() for f in self.root.iterdir()})
        if expected:
            self.assertEqual(result.stdout, "")
            self.assertIn("DYM", result.stderr)
            return
        return json.loads(result.stdout)

    def test_matches_units_by_kind_and_number_not_by_filename_or_first_date(self):
        old = '<ModifierId>private-user-A</ModifierId><ModifyDate>1700000000123</ModifyDate>'
        new = '<ModifierId>private-user-B</ModifierId><ModifyDate>1700000001124</ModifyDate>'
        nested = '<Items><Control><ModifyDate>9999999999999</ModifyDate><Name>private-body</Name></Control></Items>'
        left = export(unit("Entity", audit=old), unit("Form", audit=old, inner=nested))
        right = export(unit("Form", audit=new, inner=nested), unit("Entity", audit=old))
        data = self.compare(left, right)
        self.assertEqual(data["before"]["sha256"], hashlib.sha256(left).hexdigest())
        self.assertEqual(data["after"]["file"], "renamed.dym")
        self.assertEqual(data["before"]["packageVersion"], "7")
        rows = {(u["kind"], u["number"]): u for u in data["units"]}
        entity, form = rows["entity", "demo"], rows["form", "demo"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(form["status"], "matched")
        self.assertEqual(form["audit"]["header"]["deltaMs"], 1001)
        self.assertIs(form["audit"]["header"]["modifierChanged"], True)
        self.assertEqual(form["audit"]["header"]["before"]["modifyDateUtc"], "2023-11-14T22:13:20.123Z")
        self.assertEqual(entity["audit"]["header"]["deltaMs"], 0)
        self.assertIs(entity["audit"]["header"]["modifierChanged"], False)
        self.assertNotIn("payload", form["audit"])

    def test_header_never_borrows_a_payload_or_descendant_date(self):
        left = export(unit("Form", audit="<ModifyDate>1700000000</ModifyDate>",
                           inner="<ModifyDate>1700000000001</ModifyDate>"))
        right = export(unit("Form", inner="<ModifyDate>1700000000000</ModifyDate>"))
        audit = self.compare(left, right)["units"][0]["audit"]
        self.assertEqual(audit["header"]["before"]["timeStatus"], "unknown-format")
        self.assertEqual(audit["header"]["after"]["timeStatus"], "missing")
        self.assertIsNone(audit["header"]["deltaMs"])
        self.assertIsNone(audit["header"]["modifierChanged"])
        self.assertEqual(audit["payload"]["deltaMs"], -1)
        self.assertEqual(audit["header"]["before"]["version"], "5")

    def test_renumber_and_changed_design_id_do_not_imply_same_object(self):
        old = export(unit("Form", "old"), unit("Entity"))
        new = export(unit("Form", "new"), unit("Entity", identity="unit-B"))
        rows = {u["number"]: u for u in self.compare(old, new)["units"]}
        self.assertEqual(rows["new"]["status"], "added")
        self.assertEqual(rows["old"]["status"], "removed")
        self.assertIsNone(rows["new"]["audit"]["header"]["before"])
        self.assertEqual(rows["demo"]["status"], "identity-changed")
        self.assertIsNone(rows["demo"]["audit"]["header"]["deltaMs"])

    def test_invalid_and_ambiguous_documents_fail_closed_without_output(self):
        good = export(unit("Form"))
        for case, bad in {
            "duplicate": export(unit("Form"), unit("Form")),
            "two-dates": export(unit("Form", audit="<ModifyDate>1</ModifyDate>" * 2)),
            "blank-number": export(unit("Form", name="")),
            "malformed": good[:-1],
            "unknown-encoding": b'<?xml version="1.0" encoding="invalid-encoding"?>' + good,
            "unrelated": b'<Other/>',
            "empty": export(),
            "doctype": b'<!DOCTYPE DeployMetadata [<!ENTITY x "private-body">]>' + good,
        }.items():
            with self.subTest(case=case):
                self.compare(good, bad, 2)


if __name__ == "__main__":
    unittest.main()
