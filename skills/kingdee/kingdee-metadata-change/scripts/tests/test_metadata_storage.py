"""Local native XML/ZIP and catalog snapshots. No platform or database access."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

GUARD = Path(__file__).resolve().parents[1] / "metadata_package_guard.py"
MAIN = "<BillEntity><Id>E</Id><TableName>t_main</TableName></BillEntity>"
FIELD = "<TextField><Id>F</Id><Key>title</Key><FieldName>f_title</FieldName></TextField>"
ENTRY = "<EntryEntity><Id>L</Id><TableName>t_lines</TableName></EntryEntity>"
SCOPE = {"environment": "dev", "database": "fixture", "entity": "E"}


def physical(owner, table, column=None, **extra):
    row = dict(owner=owner, schema="public", table=table, **extra)
    if column is not None:
        row["column"] = column
    return row


def mapped(*rows, nonstored=()):
    return dict(SCOPE, reference="original runtime mapping", objects=list(rows), nonStored=list(nonstored))


def catalog(mapping, absent=("F",), retired=False):
    rows = []
    for r in mapping["objects"]:
        row = dict(schema=r["schema"], table=r["table"], exists=False, dependencies=[], consumers=[])
        if "column" in r:
            row.update(column=r["column"], tableExists=True)
        rows.append(row)
    return dict(SCOPE, platform=dict(reference="platform export", entityPresent=not retired, absent=list(absent)),
                catalog="catalog snapshot", objects=rows)


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.old = self.write("old.zip", MAIN + FIELD)
        self.new = self.write("new.zip", MAIN)
        self.column = physical("F", "t_main", "f_title")
        self.main = physical("E", "t_main", role="main")
        self.map = mapped(self.column)

    def write(self, filename, items, kind="Entity", identity="E"):
        p = self.root / filename
        text = f"<{kind}Metadata><Id>{identity}</Id><Items>{items}</Items></{kind}Metadata>"
        if filename.endswith(".zip"):
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("design.dym", f"<DeployMetadata><DesignMetas><Design{kind}Meta><DataXml>"
                           f"{text}</DataXml></Design{kind}Meta></DesignMetas></DeployMetadata>")
        else:
            p.write_text(text)
        return p

    def check(self, mapping=None, readback=None, *, retire=None, rc=2):
        cmd = [sys.executable, "-B", GUARD, "review-storage", self.old]
        cmd += ["--retire", retire] if retire else ["--candidate", self.new]
        for name, data in (("mapping", mapping), ("readback", readback)):
            if data is not None:
                (self.root / name).write_text(json.dumps(data))
                cmd.extend(["--" + name, name])
        inputs = {p: p.read_bytes() for p in self.root.iterdir()}
        r = subprocess.run(cmd, cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        self.assertEqual(inputs, {p: p.read_bytes() for p in self.root.iterdir()})
        return json.loads(r.stdout)

    def test_separate_mapping_and_readback(self):
        self.assertEqual(self.check()["removed"], ["F"])
        self.assertEqual(self.check(self.map)["status"], "awaiting-readback")
        self.assertEqual(self.check(self.map, catalog(self.map), rc=0)["status"], "verified")

    def test_residue_parent_table_and_dependency_fail_independently(self):
        for key, value, reason in (("exists", True, "residual"), ("tableExists", False, "parent-table-not-confirmed"),
                                   ("dependencies", ["view"], "dependency-or-consumer"),
                                   ("consumers", ["other entity"], "dependency-or-consumer")):
            result = catalog(self.map)
            result["objects"][0][key] = value
            self.assertEqual(self.check(self.map, result)["issues"][0]["reason"], reason)

    def test_scope_platform_and_catalog_must_match(self):
        for patch in ({"database": "wrong"}, {"environment": "other"}, {"entity": "other"}, {"catalog": ""},
                      {"objects": []}, {"platform": {"entityPresent": True, "absent": [], "reference": "query"}}):
            self.check(self.map, {**catalog(self.map), **patch})
        for field in ("exists", "consumers", "dependencies"):
            result = catalog(self.map)
            del result["objects"][0][field]
            self.check(self.map, result)

    def test_no_virtual_or_wrong_table_or_auxiliary_shortcuts(self):
        for bad in (mapped(nonstored=["F"]), mapped(physical("F", "other", "f_title")),
                    mapped(physical("F", "t_main", "wrong")), mapped(physical("F", "t_aux", role="auxiliary")),
                    mapped(self.column, self.column)):
            self.check(bad, catalog(bad))
        bad = mapped(nonstored=["E", "F"])
        self.check(bad, catalog(bad, (), True), retire="E")

    def test_entry_field_on_its_real_table(self):
        child = FIELD.replace("<Key>", "<ParentId>L</ParentId><Key>")
        self.old = self.write("before.xml", MAIN + ENTRY + child)
        self.new = self.write("after.xml", MAIN + ENTRY)
        self.check(self.map, catalog(self.map))
        correct = mapped(physical("F", "t_lines", "f_title"))
        self.check(correct, catalog(correct), rc=0)

    def test_retirement_requires_main_entry_language_and_all_split_tables(self):
        extra = '<MuliLangTextField action="edit" oid="inherited"/>'
        root = MAIN.replace("</BillEntity>", "<SplitTables><SplitTable/><SplitTable/></SplitTables></BillEntity>")
        self.old = self.write("before.dym", root + FIELD + ENTRY + extra)
        rows = [self.main, physical("L", "t_lines", role="entry"), physical("E", "i18n", role="language"),
                physical("E", "extension1", role="auxiliary"), physical("E", "extension2", role="auxiliary")]
        for i in range(len(rows)):
            subset = mapped(*(rows[:i] + rows[i + 1:]))
            self.check(subset, catalog(subset, (), True), retire="E")
        full = mapped(*rows)
        self.check(full, catalog(full, (), True), retire="wrong")
        self.check(full, catalog(full, (), True), retire="E", rc=0)
        result = catalog(full, (), True)
        result["objects"][1]["exists"] = True
        self.assertEqual(self.check(full, result, retire="E")["issues"][0]["object"], ["public", "t_lines"])

    def test_delete_just_entry_and_its_children(self):
        self.old = self.write("before.xml", MAIN + ENTRY + FIELD.replace("<Key>", "<ParentId>L</ParentId><Key>"))
        entry = mapped(physical("L", "t_lines", role="entry"))
        self.check(entry, catalog(entry, ("L", "F")), rc=0)
        self.new = self.write("broken.xml", MAIN + FIELD.replace("<Key>", "<ParentId>L</ParentId><Key>"))
        self.check(entry, catalog(entry, ("L",)))

    def test_compound_and_localized_columns(self):
        self.old = self.write("range.xml", MAIN + "<DateRangeField><Id>F</Id><StartDateFieldName>f_from"
                              "</StartDateFieldName><EndDateFieldName>f_to</EndDateFieldName></DateRangeField>")
        start, end = [physical("F", "t_main", name) for name in ("f_from", "f_to")]
        self.check(mapped(start), catalog(mapped(start)))
        self.check(mapped(start, end), catalog(mapped(start, end)), rc=0)
        self.old = self.write("lang.xml", MAIN + FIELD.replace("TextField", "MuliLangTextField"))
        self.check(self.map, catalog(self.map))
        lang = mapped(physical("F", "t_labels", "f_title", role="language"))
        self.check(lang, catalog(lang), rc=0)

    def test_shared_column_must_be_retained_and_confirmed(self):
        self.new = self.write("reuse.xml", MAIN + FIELD.replace(">F<", ">G<"))
        self.check(self.map, catalog(self.map))
        retained = mapped(dict(self.column, retain="new field G"))
        after = catalog(retained)
        self.check(retained, after)
        after["objects"][0].update(exists=True, consumers=["G"])
        self.check(retained, after, rc=0)

    def test_display_rename_layout_and_nonstored(self):
        self.new = self.write("rename.xml", MAIN + FIELD.replace(">title<", ">renamed<"))
        self.assertEqual(self.check(rc=0)["removed"], [])
        self.old = self.write("layout-old.xml", "<FieldAp><FieldId>F</FieldId></FieldAp>", "Form")
        self.new = self.write("layout-new.xml", "", "Form")
        self.assertEqual(self.check(rc=0)["status"], "no-local-removal")
        self.old = self.write("calc.xml", MAIN + "<VarField><Id>F</Id></VarField>")
        self.new = self.write("plain.xml", MAIN)
        virtual = mapped(nonstored=["F"])
        self.check(virtual, catalog(virtual), rc=0)

    def test_rekey_migration_inheritance_and_incomplete_packages(self):
        for items in (MAIN + FIELD.replace("f_title", "f_new"), MAIN + FIELD * 2,
                      MAIN + '<TextField action="remove" oid="F"/>', ""):
            self.new = self.write("change.xml", items)
            self.check(self.map, catalog(self.map))
        self.new = self.write("wrong.xml", MAIN, identity="Z")
        self.check()
        self.new = self.write("only-layout.xml", "", "Form")
        self.check()
        self.new.write_text("<broken>")
        self.check()
