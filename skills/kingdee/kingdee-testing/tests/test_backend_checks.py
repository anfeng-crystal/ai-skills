"""Run the installed read-only workflows with portable positive and negative controls."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "kingdee-accept.py"


class BackendWorkflowTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="backend checks ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_flow(self, name, code, **manifests):
        for key, manifest in manifests.items():
            path = self.root / (key + ".json")
            path.write_text(json.dumps(dict(manifest, kind=key)), encoding="utf-8")
        result = subprocess.run([sys.executable, SCRIPT, "--workflow", name, self.root],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(code, result.returncode, result.stderr + result.stdout)
        answer = json.loads(result.stdout)
        self.assertEqual(("PASS", "BLOCK", "INVALID")[code], answer["result"])
        return answer

    def test_number_requires_both_readbacks_and_no_extra_allocation(self):
        with ZipFile(self.root / "entity.zip", "w") as archive:
            archive.writestr("entity.dym", """<DeployMetadata><DesignMetas><DesignEntityMeta>
<Number>sample</Number><Version>4</Version><DataXml><EntityMetadata><Items>
<BaseEntity><Key>sample</Key><BusinessControl><BusinessControl><CodeNumber>true</CodeNumber>
</BusinessControl></BusinessControl></BaseEntity></Items></EntityMetadata></DataXml>
</DesignEntityMeta></DesignMetas></DeployMetadata>""")
        coding = dict(expected={"sample": "4"}, exports=["entity.zip"])
        result = self.run_flow("team-number", 1, coding=coding)
        self.assertEqual([["serial", "missing_evidence"]], result["issues"])
        steps = [dict(page="p", type="one", op=op, company=co, short="XY", number=co+"-XY-0001",
                      allocations=n, held=True) for co, op, n in
                 [("A", "preview", 1), ("B", "preview", 0), ("B", "save", 0)]]
        self.run_flow("team-number", 0, serial=dict(steps=steps))
        steps[1].update(number="B-XY-0002", allocations=1)
        steps[2].update(number="B-XY-0002")
        self.run_flow("team-number", 1, serial=dict(steps=steps))

    def test_event_later_repair_never_substitutes_for_failed_publish(self):
        item = dict(direction="one-to-two", record="r", version="v", action="publish", id="first")
        update = dict(item, action="save", id="second")
        fields = dict(fields=["people"], values={"people": 6})
        proof = dict(mode="EVENT", status="Complete", source=dict(people=6, modified="2026-12-18T10:50:22.001+08:00"),
                     target=dict(people=6, modified="2026-12-18T10:50:22.001+08:00"))
        evidence = dict(expected=[dict(item, **fields), dict(update, **fields)],
                        observed=[dict(item, **proof, instance="i1"), dict(update, **proof, instance="i2")])
        self.run_flow("sync", 0, events=evidence)
        evidence["observed"][0]["status"] = "Failed"
        self.run_flow("sync", 1, events=evidence)
        evidence["observed"][0]["status"] = "Complete"
        proof["source"]["people"] = proof["target"]["people"] = 3
        self.run_flow("sync", 1, events=evidence)

    def test_retry_requires_identity_and_observed_version(self):
        identity = dict(environment="dev", target="sample", request="operation-a")
        evidence = dict(identity, expected="v2", baseline="v1", state="timeout")
        for proof, code, action in [
            (None, 1, "READ_BACK"),
            (dict(identity, status="Running"), 1, "READ_BACK"),
            (dict(identity, status="Complete", actual="v2"), 0, "ALREADY_DONE"),
            (dict(identity, status="Complete", actual="v1"), 1, "STOP_AND_REVIEW_RESTORE"),
            (dict(identity, status="Complete", actual="v2", request="another"), 1, "STOP")
        ]:
            result = self.run_flow("resume", code, transition=dict(evidence, observed=proof))
            self.assertEqual(action, result["checks"]["transition"]["next"])

    def test_release_cannot_substitute_for_rollback(self):
        self.run_flow("rollback", 2, bindings=dict(proposal=["a"]))
        self.run_flow("release", 2, bindings=dict(restore=["a"]))

    def test_report_default_settings_repeated_request_and_reviewed_export(self):
        raw = b"code,name\n01,alpha\n02,beta\n"
        (self.root / "approved.csv").write_bytes(raw)
        (self.root / "new.csv").write_bytes(raw)
        base = dict(version="new", scope="group")
        samples = [dict(base, id=str(i), session="same", transaction="normal", temporary_table="default",
                        status="Complete", rows=2, stage=k, seconds=s)
                   for i, (k, s) in enumerate([("first", "56.75"), ("repeat", "50.2"),
                                               ("confirm", "49.72"), ("download", "45.56")])]
        data = dict(base, samples=samples, baseline="approved.csv", export="new.csv",
                    baseline_sha256=hashlib.sha256(raw).hexdigest())
        result = self.run_flow("report", 0, report=data)
        self.assertEqual("95.28", result["checks"]["report"]["accepted_export_request_seconds"])
        self.run_flow("report", 1, report=dict(data, samples=samples[:1]+samples[2:]))
        for patch in [dict(session="other"), dict(temporary_table="off"), dict(transaction="readonly"),
                      dict(version="old"), dict(status="Failed"), dict(id="2"), dict(rows=3)]:
            self.run_flow("report", 1, report=dict(data, samples=[dict(samples[0], **patch)]+samples[1:]))
        self.run_flow("report", 1, report=dict(data, baseline_sha256="0"*64))
        self.run_flow("report", 2, report=dict(data, export="approved.csv"))
        (self.root / "new.csv").write_bytes(raw.replace(b"01", b"1"))
        result = self.run_flow("report", 1, report=data)
        self.assertEqual([[2, 1, "cell"]], result["checks"]["report"]["issues"])


if __name__ == "__main__":
    unittest.main()
