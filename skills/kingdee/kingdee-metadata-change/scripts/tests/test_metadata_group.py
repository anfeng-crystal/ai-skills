"""Small, synthetic PC layout fixtures. No platform or bundled environment required."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

GUARD = Path(__file__).resolve().parents[1] / "metadata_package_guard.py"
FIELD = "<TextField><Id>f</Id><Key>title</Key></TextField>"
PANEL = "<FlexPanelAp><Id>p</Id></FlexPanelAp>"
EDITOR = "<FieldAp><Id>c</Id><FieldId>f</FieldId><ParentId>p</ParentId></FieldAp>"
MOVE = '<FieldAp action="edit" oid="c"><Index>3</Index></FieldAp>'


def unit(kind, items, identity="base", parent=""):
    return (f"<{kind}Metadata><Id>{identity}</Id><ParentId>{parent}</ParentId>"
            f"<Items>{items}</Items></{kind}Metadata>")


def package(path, *designs):
    with zipfile.ZipFile(path, "w") as archive:
        data = "".join(f"<Design{k}Meta><DataXml>{xml}</DataXml></Design{k}Meta>" for k, xml in designs)
        archive.writestr("design.dym", f"<DeployMetadata><DesignMetas>{data}</DesignMetas></DeployMetadata>")
        archive.writestr("design.zh_CN.dymx", "<DeployMetadata/>")
    return path


class GroupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def base(self, fields=FIELD, controls=PANEL + EDITOR, parent="", name="new.zip"):
        return package(self.root / name, ("Entity", unit("Entity", fields, parent=parent)),
                       ("Form", unit("Form", controls, parent=parent)))

    def layout(self, controls=MOVE, name="child.zip"):
        return package(self.root / name, ("Form", unit("Form", controls, "child", "base")))

    def run_group(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", GUARD, "review-group", *args],
                                capture_output=True, text=True, cwd=self.root, timeout=20)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_template_reset_and_visible_are_separate(self):
        entity, form = self.root / "e.xml", self.root / "f.xml"
        entity.write_text(unit("Entity", FIELD, "tpl"))
        inherited = PANEL.replace("</FlexPanelAp>", "<Hidden>true</Hidden></FlexPanelAp>")
        form.write_text(unit("Form", inherited + EDITOR, "tpl"))
        base = self.base('<TextField action="edit" oid="f"><Name>T</Name></TextField>',
                         '<FlexPanelAp action="edit" oid="p"><Hidden action="reset"/><Visible/></FlexPanelAp>', "tpl")
        child = self.layout('<ButtonAp><Id>b</Id></ButtonAp><FlexPanelAp action="edit" oid="p">'
                            '<Visible action="reset"/></FlexPanelAp>' + MOVE)
        before = base.read_bytes(), child.read_bytes()
        out = self.run_group(base, "--template", entity, "--template", form, "--layout", child, "--all-fields")
        self.assertEqual([p["emptyRuntimeVisible"] for p in out["final"]["pages"]], [["p"], []])
        self.assertEqual(before, (base.read_bytes(), child.read_bytes()))
        self.assertIn("error", self.run_group(base, "--template", form, expected=2))

    def test_missing_duplicate_or_hidden_editor(self):
        encoded = base64.b64encode(b'{"content":"$ { display: none !important; }"}').decode()
        for body, code in [(PANEL, "missing-editor"), (PANEL + EDITOR + EDITOR, "duplicate-delta"),
                           (PANEL + EDITOR + EDITOR.replace(">c<", ">d<"), "duplicate-binding"),
                           (EDITOR, "missing-parent"),
                           (PANEL + EDITOR.replace("<Id>", "<Invisible>true</Invisible><Id>"), "designer-hidden"),
                           (PANEL.replace("<Id>", "<Hidden>true</Hidden><Id>") + EDITOR, "designer-hidden"),
                           (PANEL.replace("<Id>", f"<CustomeStyles>{encoded}</CustomeStyles><Id>") + EDITOR, "hidden-style")]:
            with self.subTest(code=code):
                out = self.run_group(self.base(controls=body), "--all-fields", expected=2)
                self.assertIn(code, [i["code"] for i in out["final"]["issues"]])

    def test_forbidden_layout_changes_and_delete(self):
        for change in (EDITOR, FIELD, '<FieldAp action="delete" oid="c"/>',
                       '<FieldAp action="edit" oid="c"><FieldId>orphan</FieldId></FieldAp>'):
            with self.subTest(change=change):
                self.run_group(self.base(), "--layout", self.layout(change), "--all-fields", expected=2)

    def test_entry_and_nested_list_scope(self):
        entities = ('<EntryEntity><Id>e</Id><Key>rows</Key></EntryEntity>' +
                    FIELD.replace("<Key>", "<ParentId>e</ParentId><Key>"))
        grid = '<EntryAp><Id>g</Id><EntryId>e</EntryId><ParentId>p</ParentId></EntryAp>'
        editor = EDITOR.replace("FieldAp", "EntryFieldAp").replace(">p<", ">g<")
        listing = ('<FormAp><Id>base</Id><ListMeta><FormMetadata><Items><ListColumnAp><Id>col</Id>'
                   '<ListFieldId>rows.title</ListFieldId></ListColumnAp></Items></FormMetadata></ListMeta>'
                   '<MobMeta><FormMetadata><Items><FieldAp><FieldId>other</FieldId></FieldAp></Items>'
                   '</FormMetadata></MobMeta></FormAp>')
        content = PANEL + grid + editor + listing
        self.run_group(self.base(entities, content), "--all-fields")
        self.run_group(self.base(entities, content.replace("rows.title", "rows.unknown")), expected=2)
        self.run_group(self.base(entities, content.replace("<EntryId>e", "<EntryId>x")), expected=2)

    def test_import_order_is_derived_from_both_intermediates(self):
        old_field = FIELD.replace(">f<", ">prior<").replace("title", "legacy")
        stale = ('<ListColumnAp><Id>x</Id><ListFieldId>legacy</ListFieldId></ListColumnAp>'
                 + EDITOR.replace(">c<", ">x1<").replace(">f<", ">prior<"))
        for shared, obsolete, order in [(False, True, "blocked"), (True, True, "layout-first"),
                                        (False, False, "base-first"), (True, False, "either")]:
            with self.subTest(order=order):
                old = self.base(old_field + FIELD, PANEL + (EDITOR if shared else ""), name="old.zip")
                previous = self.layout(stale if obsolete else "", "prior-child.zip")
                out = self.run_group(self.base(), "--layout", self.layout(), "--previous-base", old,
                                     "--previous-layout", previous, "--all-fields",
                                     expected=2 if order == "blocked" else 0)
                self.assertTrue(out["final"]["ok"])
                self.assertEqual(out["importOrder"], order)
                if obsolete:
                    self.assertEqual({i["code"] for i in out["newBaseOldLayout"]["issues"]},
                                     {"missing-field", "missing-list-field"})

    def test_new_field_requires_base_binding_even_without_all_fields(self):
        old = self.base(name="old.zip")
        new = self.base(FIELD + '<TextField><Id>f2</Id><Key>new</Key></TextField>')
        self.run_group(new, "--previous-base", old, expected=2)
        self.run_group(new, "--previous-base", old, "--layout", self.layout(), expected=2)


if __name__ == "__main__":
    unittest.main()
