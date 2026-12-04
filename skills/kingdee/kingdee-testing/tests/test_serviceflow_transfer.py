"""Scope and readback regressions for the native DTS import gate."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "kingdee_dev"))
from serviceflow_transfer import package_content_signature, parse_package, verify_task


def record(code, entity="isc_service_flow", reference=False):
    return {"number": code, "$entityname": entity, "$isref": reference, "id": "12",
            "define_json_tag": '({"nodes":{},"links":{}})'}


def dts(*rows):
    return "\n".join("(" + json.dumps(row) + ")" for row in rows).encode()


class ServiceFlowTransferTest(unittest.TestCase):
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
