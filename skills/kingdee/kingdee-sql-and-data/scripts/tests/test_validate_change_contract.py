from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "validate_change_contract.py"


class ValidateChangeContractTest(unittest.TestCase):
    def run_contract(self, contract: dict, *args: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "contract.json"
            path.write_text(json.dumps(contract), encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(SCRIPT), "--contract", str(path), *args],
                check=False,
                capture_output=True,
                text=True,
            )

    def test_accepts_safe_plan_contract(self) -> None:
        result = self.run_contract(safe_contract())
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(result.stdout)["status"], "pass")

    def test_row_change_contract_rejects_schema_deletion(self) -> None:
        for operation in ("drop_table", "drop_column"):
            with self.subTest(operation=operation):
                contract = safe_contract()
                contract.update(mode="execute-approved", approval_ref="example", operation=operation)
                result = self.run_contract(contract)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertEqual(json.loads(result.stdout)["status"], "invalid_input")

    def test_rejects_null_for_not_null_stale_count_and_missing_recompute(self) -> None:
        contract = safe_contract()
        contract["scope"] = {"where_sql": "fid in stage", "expected_rows": 56, "max_rows": 55}
        contract["assignments"][0]["mapping_missing"] = "set_null"
        contract["failure_recovery"]["recompute_scope"] = False
        result = self.run_contract(contract)
        self.assertEqual(result.returncode, 1, result.stdout)
        codes = {item["code"] for item in json.loads(result.stdout)["errors"]}
        self.assertIn("exceeds_max_rows", codes)
        self.assertIn("not_null_assignment_can_be_null", codes)
        self.assertIn("recompute_required", codes)

    def test_execute_mode_requires_approval_reference(self) -> None:
        contract = safe_contract()
        contract["mode"] = "execute-approved"
        result = self.run_contract(contract)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("missing_approval", {item["code"] for item in json.loads(result.stdout)["errors"]})

    def test_documented_insert_plan_and_approved_contract(self) -> None:
        contract = documented_insert_contract()
        self.assertEqual(self.run_contract(contract).returncode, 0)
        contract["mode"] = "execute-approved"
        result = self.run_contract(contract)
        self.assertIn("missing_approval", {item["code"] for item in json.loads(result.stdout)["errors"]})
        contract["approval_ref"] = "approval for example_header and source key"
        for source in ("platform-long", "platform-base39", "database-generated", "mapped-key"):
            with self.subTest(source=source):
                contract["insert"]["key_source"] = source
                result = self.run_contract(contract)
                self.assertEqual(result.returncode, 0, result.stdout)

    def test_update_checks_cannot_substitute_for_insert_evidence(self) -> None:
        contract = safe_contract()
        contract["operation"] = "insert"
        contract["insert"] = {"key_source": "local-worker", "evidence_ref": "tbd", "business_key": []}
        contract["concurrency"]["absence_guard"] = "select-not-exists"
        result = self.run_contract(contract)
        self.assertEqual(result.returncode, 1)
        codes = {item["code"] for item in json.loads(result.stdout)["errors"]}
        self.assertTrue({
            "invalid_insert_key_source", "insert_key_evidence_required", "insert_business_key_required",
            "no_old_value_for_insert", "absence_check_required", "insert_concurrency_guard_required", "insert_concurrency_evidence_required",
            "inserted_image_required", "safe_delete_required",
        } <= codes, codes)

    def test_documented_fixture_keys_are_exact_repeatable_and_scoped(self) -> None:
        contract = fixture_contract()
        self.assertNotIn("candidate_keys", json.loads(self.run_contract(contract).stdout))
        contract["insert"]["fixture"]["rows"] = ["first", "second"]
        contract["scope"].update(expected_rows=2, max_rows=2)

        def candidates():
            result = self.run_contract(contract, "--fixture-keys")
            self.assertEqual(result.returncode, 0, result.stdout)
            return json.loads(result.stdout)["candidate_keys"]

        keys = candidates()
        self.assertEqual(set(keys), {"first", "second"})
        self.assertEqual(len(set(keys.values())), 2)
        self.assertTrue(all(isinstance(k, str) and 0 < int(k) < 2**63 for k in keys.values()))
        contract["insert"]["fixture"]["rows"].reverse()
        self.assertEqual(keys, candidates())
        contract["target"]["table"] = "example_entry"
        self.assertTrue(set(keys.values()).isdisjoint(candidates().values()))
        contract["target"]["table"] = "example_header"
        contract["insert"]["fixture"]["batch"] = "TST_example_02"
        self.assertNotEqual(keys, candidates())

    def test_production_fixture_uses_its_own_scope_and_needs_write_approval(self) -> None:
        contract = fixture_contract()
        dev = json.loads(self.run_contract(contract, "--fixture-keys").stdout)["candidate_keys"]
        contract["environment"] = "prod"
        for approval in ("", "tbd", None):
            contract["approval_ref"] = approval
            result = self.run_contract(contract, "--fixture-keys")
            self.assertEqual(result.returncode, 1)
            self.assertNotIn("candidate_keys", json.loads(result.stdout))
        contract["approval_ref"] = "approved isolated production fixture"
        result = self.run_contract(contract, "--fixture-keys")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotEqual(dev, json.loads(result.stdout)["candidate_keys"])
        contract["insert"]["fixture"]["temporary"] = False
        self.assertEqual(self.run_contract(contract, "--fixture-keys").returncode, 1)

    def test_fixture_requires_one_nonnullable_assignment_for_the_actual_key(self) -> None:
        original = fixture_contract()["assignments"]
        key, *other = original
        for assignments in (other, original + [key], [dict(key, nullable=True, mapping_missing="set_null"), *other],
                            [dict(key, column="wrong_id"), *other], [dict(key, nullable=None), *other]):
            with self.subTest(assignments=assignments):
                contract = fixture_contract()
                contract["assignments"] = assignments
                result = self.run_contract(contract, "--fixture-keys")
                self.assertEqual(result.returncode, 1)
                report = json.loads(result.stdout)
                self.assertNotIn("candidate_keys", report)
                self.assertIn("fixture_requires_exact_key_assignment", {e["code"] for e in report["errors"]})

    def test_no_fixture_keys_for_plans_formal_records_or_unsafe_inserts(self) -> None:
        for section, field, value in [
            (None, "mode", "plan-only"), (None, "approval_ref", ""),
            (None, "environment", "unknown"), (None, "change_kind", {}),
            ("fixture", "rows", ["row.1"]), ("target", "key_columns", ["wrong_key"]),
            (None, "environment", None), (None, "change_kind", "entity-migration"),
            ("target", "key_columns", ["parent", "child"]),
            ("insert", "evidence_ref", "tbd"), ("insert", "key_source", "platform-long"),
            ("fixture", "key_type", "uuid"), ("fixture", "opaque_key", False),
            ("fixture", "temporary", False), ("fixture", "cleanup_ref", ""),
            ("fixture", "batch", ""), ("fixture", "rows", ["x", "y"]),
            ("fixture", "rows", [None]), ("fixture", "rows", ["row", "row"]),
            ("concurrency", "absence_guard", "not-exists"), ("rollback", "compare_before_delete", False),
        ]:
            with self.subTest(section=section, field=field, value=value):
                contract = fixture_contract()
                if value == ["row", "row"]:
                    contract["scope"].update(expected_rows=2, max_rows=2)
                if section == "fixture":
                    contract["insert"]["fixture"][field] = value
                else:
                    (contract[section] if section else contract)[field] = value
                result = self.run_contract(contract, "--fixture-keys")
                self.assertIn(result.returncode, (1, 2))
                self.assertNotIn("candidate_keys", json.loads(result.stdout))
        for contract in (safe_contract(), documented_insert_contract()):
            contract.update(mode="execute-approved", approval_ref="approved")
            result = self.run_contract(contract, "--fixture-keys")
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("candidate_keys", json.loads(result.stdout))

    def test_insert_requires_explicit_operation_and_nullable_mapping(self) -> None:
        contract = documented_insert_contract()
        del contract["operation"]
        result = self.run_contract(contract)
        self.assertIn("insert_operation_required", {item["code"] for item in json.loads(result.stdout)["errors"]})
        contract["operation"] = "insert"
        contract["assignments"].append({"column": "fnote", "mapping_missing": "set_null"})
        result = self.run_contract(contract)
        self.assertIn("insert_nullability_unknown", {item["code"] for item in json.loads(result.stdout)["errors"]})
        contract["assignments"][-1]["nullable"] = True
        self.assertEqual(self.run_contract(contract).returncode, 0)

    def test_special_change_kinds_require_extra_evidence(self) -> None:
        expected = {
            "relationship-remap": "relationship_evidence_required",
            "entity-migration": "storage_topology_required",
            "symptom-repair": "causal_target_required",
        }
        for change_kind, expected_code in expected.items():
            with self.subTest(change_kind=change_kind):
                contract = safe_contract()
                contract["change_kind"] = change_kind
                result = self.run_contract(contract)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(expected_code, {item["code"] for item in json.loads(result.stdout)["errors"]})

    def test_entity_migration_rejects_empty_self_certified_topology(self) -> None:
        contract = safe_contract()
        contract["change_kind"] = "entity-migration"
        contract["storage_topology"] = {
            "enumerated": True,
            "multilingual_tables": [],
            "entry_tables": [],
            "relation_tables": [],
            "reference_strategy": "unknown",
            "import_order": "unknown",
            "orphan_check": True,
        }
        result = self.run_contract(contract)
        self.assertEqual(result.returncode, 1, result.stdout)
        codes = {item["code"] for item in json.loads(result.stdout)["errors"]}
        self.assertIn("table_classes_required", codes)
        self.assertIn("reference_strategy_required", codes)
        self.assertIn("import_order_required", codes)

    def test_entity_migration_accepts_evidenced_absent_table_classes(self) -> None:
        contract = safe_contract()
        contract["change_kind"] = "entity-migration"
        contract["storage_topology"] = safe_storage_topology()
        result = self.run_contract(contract)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(result.stdout)["status"], "pass")


def documented_insert_contract() -> dict:
    reference = SCRIPT.parents[1] / "references" / "insert-with-platform-id.md"
    example = reference.read_text(encoding="utf-8").split("```json\n", 1)[1].split("\n```", 1)[0]
    return json.loads(example)


def fixture_contract() -> dict:
    contract = documented_insert_contract()
    reference = SCRIPT.parents[1] / "references" / "test-fixtures.md"
    example = reference.read_text(encoding="utf-8").split("```json\n", 1)[1].split("\n```", 1)[0]
    contract.update(mode="execute-approved", approval_ref="approved temporary fixture", insert=json.loads(example))
    return contract


def safe_contract() -> dict:
    return {
        "version": 1,
        "mode": "plan-only",
        "change_kind": "direct",
        "environment": "prod",
        "target": {"database": "db", "schema": "public", "table": "target", "key_columns": ["fid"]},
        "scope": {"where_sql": "fid in stage", "expected_rows": 10, "max_rows": 10},
        "stage": {"enabled": True, "unique_key": ["fid"], "rejects_unmapped": True},
        "assignments": [{"column": "fk_target_org", "nullable": False, "mapping_missing": "preserve_old"}],
        "transaction": True,
        "before_image": {"enabled": True},
        "concurrency": {"compare_old_values": True},
        "rollback": {"compare_before_restore": True},
        "verification": {"exact_affected_rows": True, "postcheck": True},
        "failure_recovery": {"rollback": True, "recompute_scope": True},
    }


def safe_storage_topology() -> dict:
    return {
        "enumerated": True,
        "classes": {
            "main": {"status": "present", "tables": ["t_main"], "evidence_ref": "metadata entity table mapping"},
            "multilingual": {"status": "confirmed_absent", "tables": [], "evidence_ref": "metadata field storage audit"},
            "entries": {"status": "confirmed_absent", "tables": [], "evidence_ref": "entry metadata audit"},
            "relations": {"status": "confirmed_absent", "tables": [], "evidence_ref": "relation metadata audit"},
        },
        "reference_strategy": "reuse verified target references",
        "import_order": ["t_main"],
        "parent_keys": {"t_main": "root table; primary key fid"},
        "id_mapping": {"t_main": "old fid to new fid mapping"},
        "row_count_checks": {"t_main": {"before": "bounded source count", "after": "exact target count"}},
        "orphan_check": True,
    }


if __name__ == "__main__":
    unittest.main()
