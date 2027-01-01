from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import unittest
import zipfile


GUARD = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-metadata-change") / 'scripts' / 'metadata_package_guard.py'


def make_package(path, name, identity, body='', comment=b''):
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('form.dym', f'<FormMetadata><Id>{identity}</Id><Number>{name}</Number>{body}</FormMetadata>')
        archive.comment = comment


class ReviewBatchTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.before, self.candidate, self.report = root / 'before', root / 'candidate', root / 'detail.json'
        self.before.mkdir()
        self.candidate.mkdir()
        for folder in (self.before, self.candidate):
            make_package(folder / 'supplier.zip', 'supplier', '101')
            make_package(folder / 'dependent.zip', 'dependent', '202', '<BaseEntityId>101</BaseEntityId>')

    def test_rule_reference_uses_runtime_source_and_version(self):
        source = self.candidate / "link.zip"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("link.dym", """<DeployMetadata><DesignMetas>
            <DesignFormMeta><DataXml><FormMetadata><Id>1</Id><Number>child</Number></FormMetadata></DataXml></DesignFormMeta>
            <DesignEntityMeta><Number>child</Number><Version>12345</Version><DataXml><EntityMetadata>
            <RefBillField><Key>src</Key><RefProps><RefProp><Name>store.id</Name></RefProp></RefProps></RefBillField>
            <BizRule><Id>61</Id><PreCondition>src . store.id = store.id AND note = 'src.unused.id'</PreCondition></BizRule>
            </EntityMetadata></DataXml></DesignEntityMeta></DesignMetas></DeployMetadata>""")
        runtime = dict(Name="child", Version="1.7.12345.2024-01-01", Properties=[dict(Properties=[
            dict(Name="src", _Type_="RefBillProp", BillEntityId="parent")])],
            RefPropTypes=[dict(Id="parent", Props="billno"), dict(Id="other", Props="store.id")])

        def check(status, snapshot=None):
            cmd = [sys.executable, "-S", GUARD, "review-formulas", source]
            if snapshot is not None:
                self.report.write_text(json.dumps(snapshot), encoding="utf-8")
                cmd += ["--runtime-entity", self.report]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            self.assertEqual(0 if status == "projected" else 2, proc.returncode, proc.stderr + proc.stdout)
            result = json.loads(proc.stdout)
            if status == "invalid":
                self.assertIn("error", result)
                return
            finding, = result["packages"][0]["referenceFindings"]
            self.assertEqual(("src.store.id", status), (finding["path"], finding["status"]))
            self.assertEqual(result["needsReview"], status != "projected")

        check("needs-runtime-reference")
        check("invalid", {})
        check("missing-runtime-reference", runtime)
        runtime["RefPropTypes"][0]["Props"] += ",store.id"
        check("runtime-version-mismatch", dict(runtime, Version="1.7.123456.2024-01-01"))
        check("needs-runtime-reference", dict(runtime, Name="sibling"))
        check("projected", runtime)

        source.rename(self.candidate / "link.zip")
        proof = self.report.with_name("entity.json")
        flags = ["--brief", "--runtime-entity", proof]
        def review(data, code):
            proof.write_text(json.dumps(data))
            brief, report = self.run_batch(code, *flags)
            self.assertEqual(code == 0, not brief["references"])
            return dict(brief, checks=report["summary"]["checks"])
        self.assertEqual("needs-runtime-reference", self.run_batch(2, "--brief")[0]["references"][0]["status"])
        self.assertEqual(1, review(runtime, 0)["checks"]["localChecked"])
        self.assertEqual(3, review(runtime, 0)["checks"]["localReused"])
        mismatch = review(dict(runtime, Version="123456"), 2)
        self.assertEqual("runtime-version-mismatch", mismatch["references"][0]["status"])
        self.assertEqual(2, mismatch["checks"]["localReused"])
        runtime["RefPropTypes"][0]["Props"] = "billno"
        failed = review(runtime, 2)["references"][0]
        self.assertEqual(("store.id", "61", str(proof)), (failed["missing"], failed["actionId"], failed["runtimeSource"]))
        self.assertEqual("needs-runtime-reference", self.run_batch(2, "--brief")[0]["references"][0]["status"])

    def test_language_must_belong_to_the_same_main_version(self):
        def write(version, identity="live"):
            with zipfile.ZipFile(self.candidate / "bill.zip", "w") as pack:
                for filename, rev, ident in [("bill.dym", "7", "live"), ("bill.zh_CN.dymx", version, identity)]:
                    units = ("<DesignFormMetaL><Number>bill</Number></DesignFormMetaL>"
                             "<DesignEntityMetaL><Number>bill</Number></DesignEntityMetaL>"
                             if filename.endswith(".dymx") else
                             "<DesignFormMeta><Number>bill</Number><DataXml><FormMetadata><Id>42</Id>"
                             "<Number>bill</Number></FormMetadata></DataXml></DesignFormMeta>")
                    pack.writestr(filename, f"<DeployMetadata><Version>{rev}</Version><Id>{ident}</Id>"
                                  f"<DesignMetas>{units}</DesignMetas></DeployMetadata>")
        write("7")
        self.run_batch(0)
        for version, owner in [("8", "live"), ("7", "other"), ("", "live")]:
            write(version, owner)
            _, report = self.run_batch(2)
            self.assertIn("language-owner-version-mismatch", report["issues"][0]["reason"])


    def run_batch(self, code, *flags):
        proc = subprocess.run([sys.executable, '-S', GUARD, 'review-batch', self.before, self.candidate,
                               '--report', self.report, *flags], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, code, (proc.stdout, proc.stderr))
        return json.loads(proc.stdout), json.loads(self.report.read_text())['payload']

    def test_inspect_required_reads_separate_packages_without_a_candidate_or_report(self):
        one = self.before / "supplier.zip"
        layout = self.candidate / "dependent.zip"
        make_package(one, "supplier", "101", """
          <TextField><Key>owner</Key><MustInput>true</MustInput><MustInputCondition action="reset"/></TextField>
          <TextField><Key>other</Key><MustInputCondition>{"RuleCondition":"type = 2"}</MustInputCondition></TextField>
          <Operation oid="O" action="edit"><Validations><MustInputValidation oid="V" action="edit">
           <PreCondition><PreCondition><RuleCondition>kind &lt;&gt; 2</RuleCondition></PreCondition></PreCondition>
           <Enabled>false</Enabled></MustInputValidation></Validations></Operation>
          <Operation><Key>submit</Key><Validations><MustInputValidation>
           <Enabled>true</Enabled><SkipMustInput/></MustInputValidation></Validations></Operation>""")
        make_package(layout, "dependent", "202", """
          <ParentId>101</ParentId><BarItemAp><Key>next</Key><OperationKey>saveandnew</OperationKey></BarItemAp>
          <BarItemAp action="edit" oid="B"><CommitValidate>false</CommitValidate></BarItemAp>""")
        files = {p: p.read_bytes() for p in self.before.parent.rglob("*.zip")}
        output = subprocess.check_output([sys.executable, GUARD, "inspect-required", one, layout], text=True)
        first, second = json.loads(output)["packages"]
        import hashlib
        self.assertEqual(first["sha256"], hashlib.sha256(files[one]).hexdigest())
        single = first["members"][0]
        self.assertEqual(single["fields"][0]["MustInputCondition"], {"action": "reset", "value": ""})
        self.assertEqual(single["fields"][1]["MustInputCondition"], "type = 2")
        draft, publish = single["operations"]
        self.assertEqual(draft["oid"], "O")
        self.assertEqual(draft["localChecks"][0]["conditions"], ["kind <> 2"])
        self.assertEqual(draft["localChecks"][0]["Enabled"], "false")
        self.assertEqual(publish["localChecks"][0]["SkipMustInput"], "")
        derived = second["members"][0]
        self.assertEqual(derived["designs"][0]["ParentId"], "101")
        self.assertEqual(derived["operations"], [])
        self.assertNotIn("CommitValidate", derived["buttons"][0])
        self.assertEqual(derived["buttons"][1]["CommitValidate"], "false")
        self.assertEqual(files, {p: p.read_bytes() for p in self.before.parent.rglob("*") if p.is_file()})
        one.write_bytes(b"broken")
        failed = subprocess.run([sys.executable, GUARD, "inspect-required", layout, one], capture_output=True)
        self.assertEqual(failed.returncode, 2)
        self.assertIn("error", json.loads(failed.stdout))

    def test_inspect_required_does_not_substitute_a_different_environment(self):
        root = self.before.parent
        catalog = root / "dev-current"
        catalog.mkdir()
        (catalog / "manifest.json").write_text('{"source":{"environment":"prod"}}')
        import os
        result = subprocess.run([sys.executable, GUARD, "inspect-required", self.before / "supplier.zip",
                                 "--knowledge", "@dev"], env={**os.environ, "KINGDEE_KNOWLEDGE_HOME": str(root)},
                                capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("dev", json.loads(result.stdout)["error"])

    def test_required_checks_are_per_operation_and_keep_empty_overrides(self):
        for folder, flag in ((self.before, '<Enabled>false</Enabled>'),
                             (self.candidate, '<SkipMustInput>true</SkipMustInput>')):
            make_package(folder / 'supplier.zip', 'supplier', '101', f"""
              <TextField><Key>owner</Key><MustInput>true</MustInput><MustInputCondition action="reset"/></TextField>
              <BarItemAp><Key>temp</Key><OperationKey>save</OperationKey><CommitValidate>false</CommitValidate></BarItemAp>
              <Operations><Operation oid="S" action="edit"><Validations>
                <MustInputValidation oid="V" action="edit">{flag}</MustInputValidation>
                <MustInputValidation oid="other" action="delete"/>
              </Validations></Operation><Operation><Key>submit</Key><Validations>
                <MustInputValidation><Enabled>true</Enabled><SkipMustInput/></MustInputValidation>
              </Validations></Operation></Operations>""")
        self.assertNotIn("required", self.run_batch(0)[0])
        flags = ("--review-required", "--control-key", "temp")
        compact, report = self.run_batch(0, "--brief", *flags)
        pair = compact["required"]["supplier"]
        self.assertEqual("false", pair["before"]["operations"][0]["validation"]["Enabled"])
        draft, deleted, submit = pair["candidate"]["operations"]
        self.assertEqual(3, pair["candidate"]["operationCount"])
        self.assertNotIn("member", draft)
        self.assertEqual("S", draft["operation"]["oid"])
        self.assertNotIn("Enabled", draft["validation"])
        self.assertEqual("true", draft["validation"]["SkipMustInput"])
        self.assertEqual("delete", deleted["validation"]["action"])
        self.assertEqual("submit", submit["operation"]["Key"])
        self.assertEqual("", submit["validation"]["SkipMustInput"])
        full, _ = self.run_batch(0, *flags)
        self.assertEqual(0, full["checks"]["inventoryChecked"])
        items = report["rows"]["supplier"]["required"]["candidate"]
        self.assertEqual(full["required"]["supplier"]["candidate"], items)
        self.assertEqual("reset", items[0]["field"]["MustInputCondition"]["action"])
        self.assertEqual("false", items[1]["button"]["CommitValidate"])
        self.assertEqual(1, compact["controlCount"])
        plain, _ = self.run_batch(0)
        self.assertNotIn("required", plain)
        self.assertEqual(0, plain["checks"]["localChecked"])

    def test_selected_controls_keep_each_view_and_do_not_reuse_another_selection(self):
        for folder, states in [(self.before, "new"), (self.candidate, "new,edit")]:
            make_package(folder / 'supplier.zip', 'supplier', '101', f"""
              <Items><FormAp><ListMeta><FormMetadata><Items>
                <BarItemAp><Key>pick</Key><Invisible>true</Invisible><OperationKey>open</OperationKey></BarItemAp>
              </Items></FormMetadata></ListMeta></FormAp>
              <VectorAp><Key>pick</Key><Id>icon</Id><Visible>{states}</Visible></VectorAp>
              <FieldAp><Key>owner</Key><Lock action="reset"/></FieldAp>
              <FieldAp><Key>pick_other</Key><Visible>new</Visible></FieldAp></Items>""")
        self.assertNotIn('controls', self.run_batch(0)[0])
        flags = ('--control-key', 'pick', '--control-key', 'missing')
        compact, detail = self.run_batch(0, '--brief', *flags)
        self.assertEqual(['missing'], compact['unmatchedControlKeys'])
        row, = compact['controls']
        self.assertEqual('supplier', row['name'])
        self.assertEqual('pick', row['key'])
        for side, expected in [('before', 'new'), ('candidate', 'new,edit')]:
            self.assertEqual(2, len(row[side]))
            views = {c['view']: c for c in row[side]}
            self.assertEqual((expected, 'VectorAp'), (views['pc']['Visible'], views['pc']['tag']))
            self.assertEqual(('true', 'open'), (views['list']['Invisible'], views['list']['OperationKey']))
        self.assertEqual(compact['controls'], detail['rows']['supplier']['controls'])
        again, _ = self.run_batch(0, *flags)
        self.assertEqual(0, again['checks']['inventoryChecked'])
        other, _ = self.run_batch(0, '--control-key', 'owner')
        self.assertEqual(0, other['checks']['localChecked'])
        self.assertEqual('reset', other['controls'][0]['candidate'][0]['Lock']['action'])
        (self.candidate / 'supplier.zip').unlink()
        short, _ = self.run_batch(2, '--control-key', 'pick')
        self.assertEqual([], short['controls'][0]['candidate'])
        self.assertIn('removed-reference-target', short['failures'])

    def test_logical_name_and_member_contents_control_delta_and_dependency_review(self):
        (self.candidate / 'supplier.zip').unlink()
        make_package(self.candidate / 'repacked.zip', 'supplier', '101', comment=b'repacked')
        first, rows = self.run_batch(0)
        self.assertEqual(first['changes']['unchanged'], 2)
        self.assertEqual(rows['rows']['supplier']['candidate']['path'], 'repacked.zip')
        self.assertEqual(rows['rows']['dependent']['dependencies'], ['supplier'])
        same, _ = self.run_batch(0)
        self.assertEqual((same['checks']['localChecked'], same['checks']['localReused']), (0, 2))
        make_package(self.candidate / 'repacked.zip', 'supplier', '101', '<Items/>')
        changed, rows = self.run_batch(0)
        self.assertEqual((changed['changes']['changed'], changed['impacted']), (1, 1))
        self.assertEqual(changed['checks']['localChecked'], 2)
        self.assertEqual(rows['rows']['supplier']['affectedDependents'], ['dependent'])
        (self.candidate / 'repacked.zip').unlink()
        for _ in range(2):
            missing, _ = self.run_batch(2)
            self.assertEqual(missing['failures'], {'removed-reference-target': 1})
            self.assertEqual(missing['checks']['associationChecks'], 1)

    def test_broken_receipt_and_identical_failed_review_are_rechecked(self):
        self.run_batch(0)
        envelope = json.loads(self.report.read_text())
        envelope['payload']['summary']['failures'] = {'edited': 1}
        self.report.write_text(json.dumps(envelope))
        rejected, _ = self.run_batch(0)
        self.assertEqual(rejected['checks']['localChecked'], 2)
        make_package(self.candidate / 'dependent.zip', 'dependent', '202',
                     '<FormulaAction><Expression>UNREGISTERED_FUNCTION()</Expression></FormulaAction>')
        for _ in range(2):
            failed, rows = self.run_batch(2)
            self.assertEqual((failed['checks']['localChecked'], failed['checks']['localReused']), (1, 1))
            self.assertEqual(failed['failures'], {'local-review-failed': 1})
            self.assertNotIn('dependent', rows['passed'].values())
        forced, _ = self.run_batch(2, '--force')
        self.assertEqual((forced['checks']['localChecked'], forced['checks']['localReused']), (2, 0))
