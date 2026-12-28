"""Regression checks for scoped registration, preservation and recovery."""
import argparse
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str((Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee_dev"))
import api_catalog as catalog
import environment
import runner


def package():
    return {
        "id": "71", "number": "queryOpenApi", "name": "API directory", "_Type_": "openapi_apilist",
        "operation": "query", "apiservicetype": "0", "httpmethod": "1", "version": "2",
        "status": "C", "enable": "1", "appid": {"number": "open", "id": "a"}, "appid_id": "a",
        "bizobject": {"number": "openapi_scriptapi", "id": "openapi_scriptapi"}, "bizobject_id": "openapi_scriptapi",
        "urlformat": "/v2/sample/open/openapi_scriptapi/queryOpenApi", "isvid": "sample",
        "bodyentryentity": [{"_Type_": "bodyentryentity", "paramname": "name", "objpropname": "name"}],
        "filter_entity": [{"_Type_": "filter_entity", "filter_column": "name", "filter_compare": "LIKE", "filter_value": "name"}],
        "respentryentity": [{"_Type_": "respentryentity", "respobjpropname": key, "respparamname": key}
                            for key in ("name", "status", "httpmethod", "version", "urlformat")],
    }


def encode(*items):
    meta = {"entityName": "openapi_apilist", "id": "71", "number": "queryOpenApi", "isRef": False}
    return ("(" + json.dumps(meta) + ")@ISC@" + json.dumps(items)).encode()


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)
        self.args = argparse.Namespace(dts=path / "catalog.dts", database="db", task_space=None, timeout=15,
                                      config=path / "config.json", app_code="Demo", token_header="accesstoken",
                                      insecure=True, expected_path="/v2/sample/item/query", name="Other")
        self.args.dts.write_bytes(encode(package()))
        self.api = catalog.read_definition(self.args.dts)
        self.row = dict(id="71", code="queryOpenApi", name="API directory", method="1", version="2", operation="query",
                        entity="openapi_scriptapi", mode="0", status="C", enabled="1", guest="0", custom=False,
                        creator="8", modifier="8", revision="1", headers=0, responses=5, inputs=1, filters=1,
                        route="/v2/sample/open/openapi_scriptapi/queryOpenApi")
        self.empty = catalog.State("7", "8", None, None, 0)
        self.registered = replace(self.empty, registration=self.row)
        self.granted = replace(self.registered, grant="9", links=1, grant_verified=True)
        self.disabled = replace(self.registered, registration=dict(self.row, enabled="0", status="D", revision="2"))
        self.emit = self.mock(catalog, "emit")
        self.mock(environment, "selected", "dev")

    def mock(self, module, name, *args, **kwargs):
        context = patch.object(module, name, *args, **kwargs)
        self.addCleanup(context.stop)
        return context.start()

    def workflow(self, before, *after):
        self.mock(catalog, "read_state", side_effect=[before, *after])
        run = catalog.CatalogVerification(self.args, "Demo", self.api)
        run.change = Mock(side_effect=lambda op: {"import": {"imported": 1, "failed": 0, "ignored": 0},
                                                 "grant": {"grantHash": None}}.get(op, {}))
        return run

    def test_dynamic_identity_and_single_read_only_definition(self):
        self.assertEqual(self.api["sha256"], sha256(self.args.dts.read_bytes()).hexdigest())
        self.assertTrue(catalog.matches(self.row, self.api))
        for override in ({"operation": "save"}, {"plugin": "x"}, {"isvid": "other"}, {"allowguest": "1"},
                         {"bizobject": {"number": "openapi_scriptapi", "id": "other"}},
                         {"extentity": [{"_Type_": "extentity", "ext_key": "hiddenplugin", "ext_value": "X"}]},
                         {"creator": package()}, {"filter_entity": []}, {"respentryentity": []}):
            with self.subTest(fields=list(override)):
                self.args.dts.write_bytes(encode(dict(package(), **override)))
                with self.assertRaisesRegex(ValueError, "unsupported_catalog_dts"):
                    catalog.read_definition(self.args.dts)
        for raw in (encode(package(), package()), encode(package()).replace(b'"id":', b'"id":0,"id":', 1),
                    encode(package()) + b"@ISC@[]"):
            self.args.dts.write_bytes(raw)
            with self.assertRaises(ValueError):
                catalog.read_definition(self.args.dts)

    def test_temporary_registration_and_grant_restore_in_order(self):
        run = self.workflow(self.empty, self.empty, self.registered, self.granted, self.granted, self.registered,
                            self.disabled, self.empty)
        self.assertEqual(run.prepare(), self.row)
        run.restore()
        self.assertEqual(run.change.call_args_list, [call(k) for k in ("import", "grant", "revoke", "disable", "delete")])
        self.emit.assert_called_with("cleanup", created=True, granted=True, registered=False, authorized=False, restored=True)

    def test_existing_registration_unchanged_on_failed_check(self):
        run = self.workflow(self.granted, self.granted, self.granted)
        try:
            run.prepare()
        finally:
            run.restore()
        run.change.assert_not_called()
        self.emit.assert_called_with("cleanup", created=False, granted=False, registered=True, authorized=True, restored=True)

    def test_unconfirmed_import_does_not_claim_concurrent_registration(self):
        run = self.workflow(self.empty, self.empty, self.registered, self.registered)
        run.change.side_effect = None
        run.change.return_value = {"imported": 0, "failed": 0, "ignored": 1}
        with self.assertRaises(ValueError):
            run.prepare()
        with self.assertRaises(ValueError):
            run.restore()
        run.change.assert_called_once_with("import")

    def test_no_revoke_of_replaced_grant_or_delete_of_changed_registration(self):
        for current in (replace(self.granted, grant="10"), replace(self.granted, grant_verified=False),
                        replace(self.registered, links=1), replace(self.registered, registration=dict(self.row, revision="2"))):
            with self.subTest(current=current):
                run = self.workflow(self.empty, current)
                run.created, run.granted = self.row, "9"
                with self.assertRaises(ValueError):
                    run.restore()
                run.change.assert_not_called()

    def test_owner_changed_after_disable_stops_deletion(self):
        changed = replace(self.disabled, registration=dict(self.disabled.registration, creator="42", modifier="42"))
        run = self.workflow(self.empty, self.registered, changed)
        run.created = self.row
        with self.assertRaises(ValueError):
            run.restore()
        run.change.assert_called_once_with("disable")

    def test_failed_readback_never_displays_stale_state_or_retries(self):
        run = self.workflow(self.empty, self.granted, ValueError("offline"))
        run.created, run.granted = self.row, "9"
        with self.assertRaisesRegex(ValueError, "offline"):
            run.restore()
        run.change.assert_called_once_with("revoke")
        self.emit.assert_called_with("cleanup", created=True, granted=True, registered=None, authorized=None, restored=False)

    def test_profile_binding_and_client_only_insecure_flag(self):
        profiles = {"dev": (None, "https://first.invalid", "1"), "prod": (None, "https://second.invalid", "2")}
        self.mock(catalog, "platform_settings", side_effect=lambda: profiles[environment.selected])
        self.args.config.write_text(json.dumps({"base_url": "https://first.invalid/ierp", "accountId": "1",
                                               "client_id": "Demo"}), encoding="utf-8")
        self.args.config.chmod(0o600)
        self.args.config_digest = sha256(self.args.config.read_bytes()).digest()
        result = {"status": "pass", "catalog": {"status": "pass", "matched_rows": 1, "coverage": "complete",
                                                  "header_count": 0, "response_count": 5}}
        child = self.mock(catalog.subprocess, "run", return_value=Mock(returncode=0, stdout=json.dumps(result)))
        catalog.run_client(self.args, self.api, self.row, "reference")
        command = child.call_args.args[0]
        self.assertIn("--insecure", command)
        self.assertEqual(command[command.index("--path") + 1], self.api["route"])
        self.assertEqual(command[command.index("--expected-path") + 1], self.args.expected_path)
        environment.select("prod")
        with self.assertRaisesRegex(ValueError, "不匹配"):
            catalog.run_client(self.args, self.api, self.row, "self")
        child.assert_called_once()

    def test_selected_environment_reaches_native_runner_without_broadening_operations(self):
        self.mock(runner, "browser_executable", return_value="offline")
        self.mock(runner, "read_operation_routes", return_value={})
        self.mock(runner, "known_browser_user", return_value="8")
        native = self.mock(runner, "run_native_process", return_value=(0, [{"step": "done"}]))
        for env in ("dev", "prod"):
            with self.subTest(env=env), patch.object(runner, "platform_settings",
                                                    return_value=(None, f"https://{env}.invalid", env)):
                environment.check_operation(argparse.Namespace(env=env, command="api-catalog", mode="verify"))
                context = dict(entity="third_app", operation="grant", api=self.api)
                runner.invoke("api-catalog", 10, context=context)
                payload = native.call_args.args[1]
                self.assertEqual((payload["environment"], payload["account"], payload["origin"]),
                                 (env, env, f"https://{env}.invalid"))
                for override in ({"entity": "other"}, {"operation": "overwrite"}, {"api": {"code": "other"}}):
                    with self.assertRaises(ValueError):
                        runner.invoke("api-catalog", 10, context=dict(context, **override))
        self.assertEqual(native.call_count, 2)
