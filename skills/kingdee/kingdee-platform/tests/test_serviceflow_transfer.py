"""Scope and readback regressions for the native DTS import gate."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest
from argparse import Namespace
from unittest.mock import patch, call
from tempfile import TemporaryDirectory
import os

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "kingdee_dev"))
import database
import environment
import serviceflow_transfer as transfer
from serviceflow_transfer import package_content_signature, parse_package, verify_task


def record(code, entity="isc_service_flow", reference=False):
    return {"number": code, "$entityname": entity, "$isref": reference, "id": "12",
            "define_json_tag": '({"nodes":{},"links":{}})'}


def dts(*rows):
    return "\n".join("(" + json.dumps(row) + ")" for row in rows).encode()


class ServiceFlowTransferTest(unittest.TestCase):
    def test_production_import_uses_production_session_and_native_wizard(self):
        import dts_transport as transport
        with patch.object(environment, "selected", "prod"), \
             patch.object(transport, "menu_parameters", return_value={}), \
             patch.object(transport, "dev_settings") as dev, \
             patch.object(transport, "production_platform_settings", return_value=({}, "https://prod.example.test", "22")), \
             patch.object(transport, "acquire_platform") as acquire, \
             patch.object(transport.DtsTransport, "act") as act:
            act.side_effect = [{"formId": "isc_dts_imp", "pageId": "wizard"}, {"k": "billno", "v": "BATCH1"}]
            with transport.DtsTransport(30) as client:
                self.assertEqual(client.open_import("list"), ("wizard", "BATCH1"))
                environment.select("dev")
                with self.assertRaisesRegex(ValueError, "会话不一致"):
                    client.open_import("list")
            dev.assert_not_called()
            acquire.assert_called_once_with("https://prod.example.test", "22")
            self.assertEqual(act.call_args_list, [
                call("list", "toolbarap", "itemClick", ["import_flow", "import_flow"], [{}, []]),
                call("wizard", "", "loadData"),
            ])

    def test_production_account_is_explicit_and_must_match(self):
        with TemporaryDirectory() as tmp, patch.object(environment, "PROJECT_ROOT", Path(tmp)), \
             patch.object(environment, "selected", "prod"), patch.dict(os.environ, {}, clear=True):
            for label in ("dev", "prod"):
                data = {"metadataAnalyzer": {"database": {"host": label + ".example.test"}},
                        "meta": {"apiUrl": "https://" + label + ".example.test/ierp"}}
                environment.config_path(label).write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "KINGDEE_PROD_ACCOUNT_ID"):
                database.production_platform_settings()
            os.environ["KINGDEE_PROD_ACCOUNT_ID"] = "22"
            self.assertEqual(database.production_platform_settings()[1:], ("https://prod.example.test", "22"))
            data["meta"]["auth"] = {"accountId": "33"}
            environment.config_path("prod").write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "不一致"):
                database.production_platform_settings()

    def test_production_replace_preview_and_apply(self):
        import dts_transport
        import serviceflows
        target = {"fid": 12, "fnumber": "FLOW", "fdefine_json_tag": record("FLOW")["define_json_tag"]}
        def task(state, progress):
            return {"task": "BATCH1", "state": state, "progress": progress, "references": [],
                    "resources": [{"code": "FLOW", "type": "服务流程(isc_service_flow)",
                                   "operation": "UPDATE", "state": state}]}
        with TemporaryDirectory() as tmp, patch.object(environment, "selected", "prod"), \
             patch.object(transfer, "design_rows", return_value=[target]) as rows, \
             patch.object(transfer, "wait_import_task") as wait, patch.object(transfer, "verify_preview_identity") as identity, \
             patch.object(serviceflows, "flow_copy_snapshot", return_value=(None, [], [], None)), \
             patch.object(dts_transport, "DtsTransport") as transport, patch("builtins.print"):
            path = Path(tmp) / "flow.dts"
            path.write_bytes(dts(record("FLOW")))
            args = Namespace(code="FLOW", file=path, timeout=30, verify_timeout=30, replace=False, parse_only=False)
            with self.assertRaisesRegex(ValueError, "--replace"):
                transfer.import_service_flow(args)
            transport.assert_not_called()
            client = transport.return_value.__enter__.return_value
            client.open_list.return_value = ("list", {})
            client.open_import.return_value = ("wizard", "BATCH1")
            parsed = task("READY", "PARSED")
            wait.side_effect = [parsed, parsed, parsed, task("SUCCESS", "IMPORTED")]
            args.parse_only = True
            self.assertEqual(transfer.import_service_flow(args), 0)
            identity.assert_called_once_with(parsed, "FLOW", 12, True)
            client.reopen_parsed.assert_not_called()
            args.parse_only, args.replace = False, True
            rows.side_effect = [[target], [{**target, "fversion": 2}]]
            with self.assertRaisesRegex(ValueError, "目标在解析后发生变化"):
                transfer.import_service_flow(args)
            client.reopen_parsed.assert_not_called()
            rows.side_effect = None
            self.assertEqual(transfer.import_service_flow(args), 0)
            client.reopen_parsed.assert_called_once_with(parsed, "FLOW")
            self.assertEqual(client.start_job.call_args.args[1:3], ("btn_import", "import"))

    def test_event_check_uses_actual_release_and_never_starts_flow(self):
        import serviceflows as flows
        args = Namespace(mode="instances", code="FLOW", db_only=True)
        row = {"id": "33", "state": "Complete", "init_mode": "MANUAL"}
        with patch.object(flows, "invoke") as invoke, patch.object(flows, "release_ids", return_value=[12]), \
             patch.object(flows, "flow_instances", return_value=[row]), patch.object(flows, "emit_flow") as emit, \
             patch.object(flows, "flow_instance", return_value=row):
            self.assertEqual(flows.operate_flow(args, {"fid": 11}, {}), 0)
            self.assertEqual(emit.call_args.args[0]["rows"], [row])
            with self.assertRaisesRegex(ValueError, "不是事件启动"):
                flows.wait_for_instance([12], set(), 10, "33", expect_event=True)
            row["init_mode"] = "EVENT"
            self.assertEqual(flows.wait_for_instance([12], set(), 10, "33", expect_event=True), 0)
            row["state"] = "Failed"
            self.assertEqual(flows.wait_for_instance([12], set(), 10, "33", expect_event=True), 1)
            invoke.assert_not_called()

    def test_export_baseline_checks_reference_content_after_publication(self):
        base = record("FLOW")
        child = {**record("CHILD", reference=True), "version": 1}
        published = {**base, "version": 1, "modifytime": "2026-12-04T15:00:00"}
        signature = package_content_signature(dts(base, child))
        self.assertEqual(package_content_signature(dts(child, published)), signature)
        self.assertNotEqual(package_content_signature(dts(published, {**child, "version": 2})), signature)
        self.assertNotEqual(package_content_signature(dts({**published, "enable": "1"}, child)), signature)

    def test_scope_rejects_other_primary_but_allows_reference(self):
        target = record("FLOW")
        reference = record("CHILD", reference=True)
        self.assertEqual(parse_package(dts(target, reference), "FLOW")[3], Counter({("isc_service_flow", "CHILD"): 1}))
        for invalid in (dts(target, record("OTHER")), dts(record("FLOW", entity="isc_apic_by_sf")), dts(reference)):
            with self.assertRaises(ValueError):
                parse_package(invalid, "FLOW")

    def test_preview_rejects_resource_or_operation_drift(self):
        target = {"code": "FLOW", "type": "服务流程(isc_service_flow)", "operation": "UPDATE", "state": "READY"}
        child = {**target, "code": "CHILD", "operation": "INSERT"}
        task = {"task": "PREVIEW", "state": "READY", "progress": "PARSED", "resources": [target], "references": [child]}
        expected = Counter({("isc_service_flow", "CHILD"): 1})
        verify_task(task, "FLOW", "UPDATE", expected, completed=False)
        for changes in ({"code": "OTHER"}, {"operation": "UPDATE"}, {"state": "FAILED"}):
            with self.assertRaises(ValueError):
                verify_task({**task, "references": [{**child, **changes}]}, "FLOW", "UPDATE", expected, completed=False)


if __name__ == "__main__":
    unittest.main()
