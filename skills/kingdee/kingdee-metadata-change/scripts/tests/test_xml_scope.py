"""Regression checks for byte patches against the bundled ordinary form model."""
import copy
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import metadata_author as author


class XmlScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.knowledge = author.Knowledge(SCRIPTS.parent / "knowledge" / "dev-current")
        cls.form = next(r["fdata"] for r in cls.knowledge.standard["form"]
                        if r["scope"] == "template" and r["fnumber"] == "bos_billtpl")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.xml = ET.fromstring(self.form)
        self.button = self.xml.find(".//BarItemAp[Key='bar_print']")
        self.change = {"action": "modify", "set": {"Visible": "init,edit"},
                       "target": {"kind": "form", "number": "bos_billtpl", "node_type": "BarItemAp",
                                  "locator": {"key": "bar_print"}}}

    def check_blocked(self, raw, changes, reason):
        path = self.root / "source.xml"
        path.write_bytes(raw)
        baseline = author.Artifact.load(path)
        contract = {"environment": "dev", "contract_version": author.CONTRACT_VERSION,
                    "baseline_sha256": author.sha256_bytes(raw), "changes": changes,
                    "baseline_provenance": {"classification": "repository-canonical", "evidence": "fixture"}}
        resolved, public = author.resolve_contract(self.knowledge, baseline, contract)
        self.assertTrue(any(reason in issue for item in public for issue in item["issues"]), reason)
        with self.assertRaises(author.ContractError):
            author.apply_resolved(baseline, resolved)
        self.assertEqual(raw, path.read_bytes())

    def test_target_identity_and_property_must_be_unique(self):
        for name in ("Key", "Id", "Visible"):
            with self.subTest(name=name):
                duplicate = copy.deepcopy(self.button.find(name))
                self.button.insert(0, duplicate)
                self.check_blocked(ET.tostring(self.xml), [self.change], name)
                self.button.remove(duplicate)

    def test_scalar_change_cannot_remove_a_nested_control_or_identity(self):
        visible = self.button.find("Visible")
        ET.SubElement(ET.SubElement(visible, "Rule"), "Id").text = "keep"
        self.check_blocked(ET.tostring(self.xml), [self.change], "Visible")

    def test_same_target_property_cannot_be_set_twice_via_different_locators(self):
        second = copy.deepcopy(self.change)
        second["target"]["locator"] = {"id": self.button.findtext("Id")}
        self.button.find("Visible").text = None
        raw = ET.tostring(self.xml, short_empty_elements=False)
        self.check_blocked(raw, [self.change, second], "Visible")
        self.check_blocked(raw, [dict(self.change, unset=["Visible"])], "Visible")

    def test_side_row_identity_cannot_be_an_ordinary_text_edit(self):
        raw = b"""<DeployMetadata><DesignMetas><DesignFormMetaL>
<Number>demo</Number><Id>main</Id><LocaleId>zh_CN</LocaleId><ModelType>BillFormModel</ModelType>
<Name>Title</Name></DesignFormMetaL></DesignMetas></DeployMetadata>"""
        for field in ("Number", "LocaleId"):
            with self.subTest(field=field):
                self.check_blocked(raw, [{"action": "modify", "set": {field: "other"},
                                         "target": {"kind": "form_l", "number": "demo",
                                                    "node_type": "DesignFormMetaL", "locator": {"id": "main"}}}],
                                   field)

    def test_self_closing_scalar_changes_only_its_own_bytes(self):
        original = (b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8"?>\r\n'
                    b'<m:FormMetadata xmlns:m="urn:example"><m:Id>same</m:Id><!--keep-->'
                    b'<m:Name note="unchanged" /><m:Other><m:Name/></m:Other></m:FormMetadata>')
        target, _ = author.span_tree(original)
        patch = author.set_scalar_patch(original, target, "Name", "A & B", [])
        expected = original.replace(b' />', b' >A &amp; B</m:Name>', 1)
        self.assertEqual(author.apply_patches(original, [patch]), expected)

    def test_patch_rejects_incompatible_encodings_and_entity_generated_spans(self):
        for raw in (
            b'<?xml version="1.0" encoding="ISO-8859-1"?><FormMetadata><Name>A</Name></FormMetadata>',
            '<FormMetadata><Name>A</Name></FormMetadata>'.encode("utf-16"),
            b'<!DOCTYPE FormMetadata [<!ENTITY x "<Name>A</Name>">]><FormMetadata>&x;</FormMetadata>',
        ):
            with self.subTest(prefix=raw[:7]), self.assertRaises(author.ContractError):
                author.span_tree(raw)

    def test_ambiguous_zip_members_do_not_overwrite_a_design_or_side_file(self):
        path = self.root / "original.zip"
        for name in ("form.dym", "scripts/user.js"):
            with self.subTest(member=name), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr("form.dym", self.form)
                    archive.writestr("scripts/user.js", "// keep")
                    archive.writestr(name, "<FormMetadata/>")
                with self.assertRaisesRegex(author.ContractError, "重名"):
                    author.Artifact.load(path)

    def test_scope_includes_namespace_mixed_content_and_exact_value(self):
        before = ET.fromstring(b'<FormMetadata><Name>A</Name><Id>stable</Id></FormMetadata>')
        for altered in (b'<Name xmlns="urn:elsewhere">A</Name>', b'added<Name>A</Name>',
                        b'<Name>A</Name>added', b'<Name> A </Name>'):
            with self.subTest(altered=altered):
                other = ET.fromstring(b'<FormMetadata>' + altered + b'<Id>stable</Id></FormMetadata>')
                self.assertNotEqual(author.structural_signature(before), author.structural_signature(other))
        spaced = ET.fromstring(b'<FormMetadata>\n  <Name>A</Name>\n<Id>stable</Id>\n</FormMetadata>')
        self.assertEqual(author.structural_signature(before), author.structural_signature(spaced))


if __name__ == "__main__":
    unittest.main()
