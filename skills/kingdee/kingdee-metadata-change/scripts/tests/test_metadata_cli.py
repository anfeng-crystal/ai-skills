"""Local end-to-end checks against the bundled, read-only DEV templates."""
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SCRIPTS = Path(__file__).resolve().parents[1]
KNOWLEDGE = SCRIPTS.parent / "knowledge" / "dev-current"


class MetadataCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(KNOWLEDGE / "standard-form.jsonl.gz", "rt", encoding="utf-8") as stream:
            record = next(r for r in map(json.loads, stream)
                          if r["scope"] == "template" and r["fnumber"] == "bos_billtpl")
        cls.form = record["fdata"]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.baseline = self.root / "original.zip"
        with zipfile.ZipFile(self.baseline, "w") as archive:
            archive.writestr("design/bill.dym", self.form)
            archive.writestr("scripts/action.js", b"// user edit")
        self.spec = self.root / "change.json"
        self.spec.write_text(json.dumps({
            "environment": "dev",
            "baseline_sha256": hashlib.sha256(self.baseline.read_bytes()).hexdigest(),
            "baseline_provenance": {"classification": "repository-canonical", "evidence": "test fixture"},
            "changes": [{
                "action": "modify",
                "target": {"kind": "form", "number": "bos_billtpl", "node_type": "BarItemAp",
                           "locator": {"key": "bar_print"}},
                "set": {"Visible": "init,edit"},
            }],
        }), encoding="utf-8")
        self.candidate = self.root / "modified.zip"
        self.rollback = self.root / "modified.zip.rollback.zip"

    def cli(self, command, *args):
        script = "metadata_knowledge.py" if command == "verify-knowledge" else "metadata_author.py"
        return subprocess.run([sys.executable, SCRIPTS / script, command, *args],
                              cwd=self.root, capture_output=True, text=True, timeout=30)

    def apply(self, output, *options):
        return self.cli("apply", KNOWLEDGE, self.baseline, "--contract", self.spec,
                        "--output", output, *options)

    def test_candidate_validates_and_rollback_restores_original_bytes(self):
        original = self.baseline.read_bytes()
        plan = self.cli("plan", KNOWLEDGE, self.baseline, "--contract", self.spec)
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertEqual(json.loads(plan.stdout)["status"], "ready")
        self.candidate.write_bytes(b"previous candidate")
        self.rollback.write_bytes(b"previous rollback")
        result = self.apply(self.candidate, "--overwrite")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "static-candidate")
        self.assertEqual(self.baseline.read_bytes(), original)
        with zipfile.ZipFile(self.candidate) as archive:
            self.assertEqual(archive.read("scripts/action.js"), b"// user edit")
            xml = ET.fromstring(archive.read("design/bill.dym"))
            self.assertEqual(xml.findtext(".//BarItemAp[Key='bar_print']/Visible"), "init,edit")
        check = self.cli("validate", KNOWLEDGE, self.baseline, self.candidate, "--contract", self.spec)
        self.assertEqual(check.returncode, 0, check.stderr)
        restored = self.root / "restored.zip"
        result = self.cli("rollback", self.candidate, self.rollback, "--output", restored)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(restored.read_bytes(), original)
        bundle = self.rollback.read_bytes()
        bad = self.cli("rollback", self.candidate, self.rollback, "--output", self.rollback, "--overwrite")
        self.assertEqual(bad.returncode, 2, bad.stdout)
        self.assertEqual(self.rollback.read_bytes(), bundle)

    def test_incorrect_source_or_environment_never_writes(self):
        original = json.loads(self.spec.read_bytes())
        for invalid in ({"environment": "test"}, {"baseline_provenance": {"classification": "ai-derived"}}):
            with self.subTest(invalid=invalid):
                self.spec.write_text(json.dumps({**original, **invalid}), encoding="utf-8")
                result = self.apply(self.candidate)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertFalse(self.candidate.exists())
                self.assertFalse(self.rollback.exists())

    def test_apply_rejects_colliding_paths_even_with_overwrite(self):
        alias = self.root / "another name.zip"
        alias.hardlink_to(self.baseline)
        original, description = self.baseline.read_bytes(), self.spec.read_bytes()
        for candidate, rollback in [(self.candidate, self.candidate), (self.baseline, self.rollback),
                                    (self.candidate, self.spec), (alias, self.rollback)]:
            with self.subTest(output=candidate.name, bundle=rollback.name):
                # Previous versions may have clobbered a fixture on the preceding subtest.
                self.baseline.write_bytes(original)
                self.spec.write_bytes(description)
                before = {p.name: p.read_bytes() for p in self.root.iterdir()}
                result = self.apply(candidate, "--rollback-output", rollback, "--overwrite")
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, before)

    def test_existing_rollback_does_not_leave_a_partial_candidate(self):
        self.rollback.write_bytes(b"keep")
        result = self.apply(self.candidate)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertFalse(self.candidate.exists())
        self.assertEqual(self.rollback.read_bytes(), b"keep")

    def test_invalid_rollback_parent_leaves_existing_candidate_intact(self):
        self.candidate.write_bytes(b"old candidate")
        blocker = self.root / "not a folder"
        blocker.write_bytes(b"keep")
        result = self.apply(self.candidate, "--rollback-output", blocker / "save.zip", "--overwrite")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertEqual(self.candidate.read_bytes(), b"old candidate")
        self.assertEqual(blocker.read_bytes(), b"keep")

    def test_verify_and_plan_reject_incomplete_knowledge_manifest(self):
        root = self.root / "knowledge"
        shutil.copytree(KNOWLEDGE, root)
        manifest = root / "manifest.json"
        original = manifest.read_bytes()
        for section, key in [("standard_record_files", "standard-form.jsonl.gz"),
                             ("payload_sha256", "form-types.json"),
                             ("counts", "models")]:
            with self.subTest(section=section):
                data = json.loads(original)
                del data[section][key]
                manifest.write_text(json.dumps(data), encoding="utf-8")
                verify = self.cli("verify-knowledge", root)
                plan = self.cli("plan", root, self.baseline, "--contract", self.spec)
                self.assertEqual((verify.returncode, plan.returncode), (1, 2))
                self.assertNotIn("Traceback", verify.stderr + plan.stderr)
