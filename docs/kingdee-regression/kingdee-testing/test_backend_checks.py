"""Run the installed read-only workflows with portable positive and negative controls."""
from pathlib import Path
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

SCRIPT = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-testing") / "scripts" / "kingdee-accept.py"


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

    def test_regression_does_not_lose_an_omitted_case(self):
        (self.root / "proof.json").write_text("{}", encoding="utf-8")
        conditions = {"form": "v2"}
        cases = [dict(id="reopen", depends=["form"], attempts=[
            dict(versions=conditions, result="pass", evidence="proof.json")])]
        def check(code, ids):
            return self.run_flow("regression", code, regression=dict(
                versions=conditions, cases=cases, requiredCases=ids)).get("checks", {}).get("regression")

        self.assertEqual(check(0, None), check(0, ["reopen"]))
        result = check(1, ["save-stay", "reopen", "reject"])
        self.assertEqual([["save-stay", "missing_case"], ["reject", "missing_case"]], result["issues"])
        self.assertEqual(["reopen"], result["actions"]["reuse"])
        for ids in ("save", ["x", "x"], [""], [None], []):
            check(2, ids)

    def test_regression_reuses_only_matching_evidence(self):
        (self.root / "record.json").write_text("{}", encoding="utf-8")
        versions = dict(open="v1", submit="v2", role="owner")
        def case(key, deps, *rows):
            return dict(id=key, depends=deps, attempts=[
                dict(round=n, result=result, evidence="record.json", versions=at)
                for n, result, at in rows])

        old = dict(submit="v1")
        now = dict(submit="v2")
        cases = [
            case("open", ["open"], (1, "pass", dict(open="v1"))),
            case("submit", ["submit"], (1, "fail", old), (2, "pass", now)),
            case("upstream", ["submit", "role"], (1, "pass", dict(submit="v1", role="owner"))),
            case("audit", ["role"], (1, "blocked", dict(role="owner"))),
            case("stock", ["submit"], (2, "fail", now)),
            case("return", ["submit"]),
        ]
        def check(code):
            result = self.run_flow("regression", code, regression=dict(versions=versions, cases=cases))
            return result.get("checks", {}).get("regression")
        observed = check(1)
        self.assertEqual(6, observed["total"])
        self.assertEqual(dict(reuse=["open", "submit"], retest=["upstream"], blocked=["audit"],
                              diagnose=["stock"], run=["return"]), observed["actions"])
        cases[:] = cases[:2]
        for item in cases:
            for attempt in item["attempts"]:
                del attempt["round"]
        self.assertEqual(["open", "submit"], check(0)["actions"]["reuse"])
        cases[0]["attempts"][0]["round"] = None
        check(2)
        del cases[0]["attempts"][0]["round"]
        (self.root / "record.json").unlink()
        self.assertEqual(["open", "submit"], check(1)["actions"]["retest"])
        cases.append(cases[0])
        check(2)
        cases[:] = [case("invalid", ["missing"])]
        check(2)
        cases[:] = [case("invalid", ["submit"], (1, "pass", now), (1, "pass", now))]
        check(2)
        cases[:] = [case("unsafe", ["submit"], (1, "pass", now))]
        cases[0]["attempts"][0]["evidence"] = "../outside"
        check(2)

    def test_native_bill_numbers_compare_opening_not_just_persistent_reads(self):
        # Separate from the project-specific grouped serial workflow.
        bindings = dict(form=1, save=1, submit=1, submitandnew=0)
        sample = dict(form="reference", bindings=bindings)
        target = dict(form="application", bindings=bindings.copy())
        row = dict.fromkeys(("opened", "saved", "listed", "reopened", "persisted"), "REQ/2026/012")
        row.update(first_save=True, saved_id="9223372036854775801", persisted_id="9223372036854775801")

        def check(status, **overrides):
            case = dict(row, **overrides)
            self.run_flow("native-number", status, **{"native-number": dict(
                reference=sample, target=target, cases=[case])})

        check(0)
        for stage in ("opened", "saved", "listed", "reopened", "persisted", "persisted_id"):
            with self.subTest(stage=stage):
                check(1, **{stage: "other"})
        check(1, first_save=False)
        check(2, first_save=None)
        check(2, opened="")
        check(2, opened="-")
        check(2, saved_id="-", persisted_id="-")
        self.run_flow("native-number", 1, **{"native-number": dict(
            reference=sample, target=target, cases=[row, row.copy()])})
        self.run_flow("native-number", 2, **{"native-number": dict(
            reference=sample, target=sample, cases=[row])})
        target["bindings"]["form"] = 0
        check(1)
        target["bindings"]["form"] = 1
        target["bindings"]["submitandnew"] = 1
        check(1)
        target["bindings"].update(submitandnew=0, save=2)
        check(1)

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

    def test_resume_matches_application_action_and_artifact(self):
        scope = dict(environment="dev", application="app", target="sample", action="import",
                     request="a", contentSha256="a"*64)
        def check(state, proof, code=1, **updates):
            data = dict(scope, state=state, expected="v2", observed=dict(scope, **proof))
            data.update(updates)
            r = self.run_flow("resume", code, transition=data)
            return r.get("checks", {}).get("transition", {}).get("next")
        self.assertEqual("ALREADY_DONE", check("timeout", dict(status="Complete", actual="v2"), 0))
        for field in ("application", "action", "contentSha256"):
            self.assertEqual("STOP", check("timeout", {field: "b"*64, "status": "Complete", "actual": "v2"}))
        self.assertEqual("CHECK_AUTHORIZATION", check("new", dict(status="Absent")))
        self.assertEqual("READ_BACK", check("timeout", dict(status="Absent")))
        check("new", {}, 2, application="")
        check("new", {}, 2, contentSha256="bad")

    def test_delta_switch_source_detects_partial_writes_and_scope_drift(self):
        scope = dict(environment="dev", request="r", target="bill")
        a, b = dict(doc="x", line="a", qty="1"), dict(doc="x", line="b", qty="0")
        c, d = dict(a, qty="0"), dict(b, qty="1")
        tables = [dict(id="lines", keys=["doc", "line"], before=[a,b], after=[c,d]),
                  dict(id="stock", keys=["id"], before=[], after=[])]
        def snap(phase, lines):
            return dict(scope, phase=phase, tables=[dict(id="lines", rows=lines),
                        dict(id="stock", rows=[dict(id="item", qty=1)])])
        data = dict(scope, tables=tables, before=snap("before", [b,a]), after=snap("after", [c,d]))
        def check(code):
            return self.run_flow("delta", code, delta=data).get("checks", {}).get("delta")
        self.assertEqual(2, len(check(0)["changes"]))
        data["after"]["tables"][0]["rows"] = [a,d]
        self.assertEqual("after", check(1)["issues"][0][2])
        data["after"] = snap("after", [a,b])
        tables[0]["after"] = [a,b]
        self.assertEqual([], check(0)["changes"])
        data["after"]["tables"][1]["rows"][0]["qty"] = True
        private = check(1)
        self.assertEqual("unexpected_change", private["issues"][0][2])
        self.assertNotIn("differences", private)
        self.assertNotIn("coverage", private)
        for params in (["--workflow", "delta", self.root], [self.root / "delta.json"]):
            proc = subprocess.run([sys.executable, SCRIPT, "--values", *params], capture_output=True, text=True)
            self.assertEqual(1, proc.returncode)
            parsed = json.loads(proc.stdout)
            details = parsed.get("checks", {}).get("delta", parsed)
            self.assertEqual([
                dict(table="lines", keys=["doc", "line"], beforeRows=2, afterRows=2,
                     changedRows=0, issueCount=0, result="PASS"),
                dict(table="stock", keys=["id"], beforeRows=1, afterRows=1,
                     changedRows=1, issueCount=1, result="BLOCK"),
            ], details["coverage"])
            difference, = details["differences"]
            self.assertEqual({"qty": 1}, difference["expected"])
            self.assertEqual({"qty": True}, difference["observed"])
        invalid = subprocess.run([sys.executable, SCRIPT, "--values", "--workflow", "resume", self.root],
                                 capture_output=True, text=True)
        self.assertEqual(2, invalid.returncode)
        data["after"] = snap("after", [a,a])
        check(2)
        data["after"] = dict(snap("after", [a,b]), request="other")
        check(2)
        data["after"] = snap("after", [a,b])
        data["after"]["tables"].pop()
        check(2)
        data["after"] = snap("after", [])
        tables[0]["after"] = []
        check(0)
        tables[0]["keys"] = []
        check(2)

    def test_release_cannot_substitute_for_rollback(self):
        self.run_flow("rollback", 2, bindings=dict(proposal=["a"]))
        self.run_flow("release", 2, bindings=dict(restore=["a"]))

    def test_missing_class_reaches_inherited_layout_but_not_unrelated_reference(self):
        spec = importlib.util.spec_from_file_location("accept", SCRIPT)
        accept = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(accept)
        def write(name, kind, body):
            with ZipFile(self.root / (name + ".zip"), "w") as z:
                z.writestr(name + ".dym", f"""<DeployMetadata><DesignMetas><Design{kind}Meta>
                    <Number>{name}</Number><Id>{name}</Id><Version>1</Version>
                    <DataXml><{kind}Metadata>{body}</{kind}Metadata></DataXml>
                    </Design{kind}Meta></DesignMetas></DeployMetadata>""")
        write("base", "Entity", "<ClassName>app.Save</ClassName>")
        write("form", "Form", "<EntityId>base</EntityId>")
        write("child", "Form", "<ParentId>form</ParentId>")
        write("other", "Form", "<Items><BaseEntityId>base</BaseEntityId></Items>")
        names = ["base", "form", "child", "other"]
        data = dict(kind="bindings", prefix="app.", repositories=[], environment="prod",
                    before=["base.zip"], absent=names[1:], candidate=[n + ".zip" for n in names],
                    proposal=["child", "other"])
        with patch.object(accept, "sources", return_value=({"app.Save"}, ["a"*40])):
            result = accept.assess(data, self.root)
            self.assertEqual([["base", "app.Save", "existing", "runtime_unknown"]], result["issues"])
            self.assertEqual({"form": ["base"], "child": ["base"]}, result["dependency_risks"])
            self.assertEqual({("form", "EntityId", "base", "base"), ("child", "ParentId", "form", "form"),
                              ("other", "BaseEntityId", "base", "base")}, set(map(tuple, result["dependency_links"])))
            self.assertEqual(["child"], result["excluded_from_proposal"])
            self.assertEqual(["other"], result["remaining_for_review"])
            self.assertNotIn("proposed_sha256", result)
            # An intermediate parent may be outside this batch.
            write("child", "Form", "<ParentId>external</ParentId><InheritPath>form,external</InheritPath>")
            self.assertEqual(["child"], accept.assess(data, self.root)["excluded_from_proposal"])
            with ZipFile(self.root / "runtime.jar", "w") as jar:
                jar.writestr("app/Save.class", bytes.fromhex("cafebabe0001"))
            data["runtime_jars"] = ["runtime.jar"]
            passed = accept.assess(data, self.root)
            self.assertEqual("PASS", passed["result"])
            self.assertNotIn("dependency_risks", passed)
            self.assertNotIn("dependency_links", passed)
            self.assertEqual({"child", "other"}, set(passed["proposed_sha256"]))
            self.assertEqual(hashlib.sha256((self.root / "child.zip").read_bytes()).hexdigest(),
                             passed["proposed_sha256"]["child"])
            for env in (None, ""):
                self.assertNotIn("proposed_sha256", accept.assess(dict(data, environment=env), self.root))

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
