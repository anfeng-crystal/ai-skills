"""Offline checks for the inventory and field cache consumed by other skills."""
import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from importlib import import_module
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
analyzer = import_module("cosmic-metadata-analyzer")


class MetadataContractTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / "cache.json"
        self.output = self.root / "summary.json"

    def summarize(self, inventory, cache, *options):
        self.cache.write_text(json.dumps(cache), encoding="utf-8")
        return subprocess.run(
            [sys.executable, SCRIPTS / "metadata_contract.py", "--inventory", inventory,
             "--quick-cache", self.cache, "--output", self.output, *options],
            cwd=self.root, capture_output=True, text=True, timeout=15,
        )

    def test_inventory_preserves_distinct_entry_points_and_enabled_values(self):
        def plugins(enabled):
            return ("<Plugins><Plugin><ClassName>sample.Shared</ClassName>"
                    f"<Enabled>{enabled}</Enabled></Plugin></Plugins>")

        page = ET.fromstring(
            f"<Form><BillFormAp>{plugins('true')}</BillFormAp>"
            f"<MobileListFormAp>{plugins('false')}</MobileListFormAp>"
            f"<MobileBillFormAp>{plugins('true')}</MobileBillFormAp>"
            f"<CardEntryViewAp>{plugins('')}</CardEntryViewAp></Form>"
        )
        op = ET.fromstring(f'<Operation action="edit" oid="op-1">{plugins("false")}</Operation>')
        bindings = analyzer.extract_form_plugins(page, "order", "单据") + analyzer.extract_op_plugins(op)
        resolved = {"source": "workspace", "code": "package sample; class Shared {}"}
        _, inventory = analyzer.save_inventory({"fnumber": "order"}, [
            {"plugin": item, "resolved": resolved} for item in bindings
        ], self.root)
        result = self.summarize(inventory, {"entityNumber": "order", "fields": [{"key": "amount"}]})
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual([(form["formId"], form["pageType"]) for form in summary["forms"]], [
            ("order(单据)", "pc-form"), ("order(单据)", "mobile-list"),
            ("order(单据)", "mobile-bill"), ("order(单据)", "entry"),
            ("operation:edit#1[op-1]", "operation"),
        ])
        items = [p for form in summary["forms"] for p in form["plugins"]]
        self.assertEqual([item["enabled"] for item in items], ["true", "false", "true", "", "false"])
        self.assertEqual({item["source"] for item in items}, {"source"})
        self.assertIn("quickCache:field_evidence_status_unknown", summary["warnings"])

    def test_no_page_identity_is_not_a_pc_binding(self):
        inv = self.root / "inventory.json"
        inv.write_text(json.dumps({"plugins": [{"className": "sample.Plugin", "enabled": False}]}))
        result = self.summarize(inv, {"entityNumber": "order"})
        self.assertEqual(result.returncode, 0, result.stderr)
        form = json.loads(self.output.read_text(encoding="utf-8"))["forms"][0]
        self.assertEqual(form["pageType"], "unknown")
        self.assertIs(form["plugins"][0]["enabled"], False)

    def test_mismatched_sources_do_not_overwrite_previous_summary(self):
        inv = self.root / "inventory.json"
        inv.write_text(json.dumps({"entity": {"fnumber": "order"}}))
        self.output.write_text("keep")
        for options in ([], ["--entity-number", "order"]):
            with self.subTest(options=options):
                result = self.summarize(inv, {"entityNumber": "receipt"}, *options)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("entity", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.output.read_text(), "keep")
