import argparse
import importlib.util
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


ENTRY = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee-platform.py"
spec = importlib.util.spec_from_file_location("platform_cli", ENTRY)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class PlatformCliTests(unittest.TestCase):
    def test_data_plan_readback_accepts_only_observed_empty_mapping_defaults(self):
        from webapi_transfer import import_design
        entity = "isc_data_copy"
        original = {"mapping_entries": [{"disable_key": True, "mapping_tar_column": "role"}]}
        reexport = {"mapping_entries": [{**original["mapping_entries"][0], "op": "", "privacy_num": ""}]}
        self.assertEqual(import_design(original, entity), import_design(reexport, entity))
        reexport["mapping_entries"][0]["disable_key"] = False
        self.assertNotEqual(import_design(original, entity), import_design(reexport, entity))
        reexport["mapping_entries"][0].update(disable_key=True, op="test")
        self.assertNotEqual(import_design(original, entity), import_design(reexport, entity))

    def test_metadata_selects_transport_before_opening_any_session(self):
        import environment
        cases = (
            ("dev", "", [], "cli", None),
            ("dev", "17", [], "browser", 17),
            ("dev", "17", ["--task-space", "21"], "browser", 21),
            ("dev", "17", ["--transport", "cli"], "cli", None),
            ("dev", "", ["--task-space", "21"], "browser", 21),
            ("prod", "17", [], "cli", None),
            ("prod", "", ["--transport", "browser"], "browser", None),
        )
        for env, value, flags, transport, space in cases:
            with self.subTest(flags=flags, env=env, value=value), patch.object(environment, "selected", "dev"), \
                    patch.dict(os.environ, KINGDEE_DEV_TASK_SPACE=value), \
                    patch.object(cli, "export_metadata", return_value=0) as export, \
                    patch.object(sys, "argv", [str(ENTRY), "--env", env, "metadata", "export",
                                               "example", "--discard", *flags]):
                self.assertEqual(cli.main(), 0)
                args = export.call_args.args[0]
                self.assertEqual((args.transport, args.task_space), (transport, space))
        for space in ("0", "-1", "wrong", str(2**53)):
            with self.subTest(space=space), patch.dict(os.environ, KINGDEE_DEV_TASK_SPACE=space), \
                    patch.object(environment, "selected", "dev"), patch.object(cli, "export_metadata") as export:
                with self.assertRaises(ValueError):
                    cli.metadata(argparse.Namespace(mode="export", transport=None))
                export.assert_not_called()

    def test_ego_recovers_only_from_session_preflight(self):
        import runner
        from contextlib import ExitStack
        reply = {"step": "platform-action", "method": "loadData"}
        with ExitStack() as stack:
            stack.enter_context(patch.object(runner.environment, "selected", "dev"))
            stack.enter_context(patch.object(runner, "platform_settings", return_value=({}, "https://dev.example.test", "123")))
            stack.enter_context(patch.object(runner, "browser_executable", return_value="browser"))
            stack.enter_context(patch.object(runner, "read_operation_routes", return_value={}))
            stack.enter_context(patch.object(runner, "known_browser_user", return_value=None))
            cache = stack.enter_context(patch.object(runner, "browser_session_cache", return_value={"path": "private"}))
            worker = stack.enter_context(patch.object(runner, "run_native_process"))
            worker.side_effect = [(1, [{"step": "platform-session-required"}]), (0, [reply])]
            self.assertEqual(runner.invoke("form-check", 10), [reply])
            self.assertEqual(worker.call_count, 2)
            cache.assert_called_once_with("https://dev.example.test", "123")
            cache.reset_mock()
            for events in ([], [{"step": "platform-session-required"}]):
                worker.reset_mock()
                worker.side_effect = [(75, events)]
                with self.assertRaisesRegex(ValueError, "任务空间"):
                    runner.invoke("metadata-import", 10, taskSpaceId=8)
                worker.assert_called_once()
                cache.assert_not_called()
            worker.side_effect = [(1, [{"step": "platform-action-response-missing"}])]
            with self.assertRaises(ValueError):
                runner.invoke("form-check", 10)
            cache.assert_not_called()

    def test_openapi_uses_existing_token_and_does_not_retry_permission_errors(self):
        import openapi
        config = {"meta": {"auth": {"type": "access_token"},
                           "endpoints": {"getMetaFields": "https://dev.example.test/ierp/test"}}}
        with patch.object(openapi, "platform_settings", return_value=(config, "https://dev.example.test", "123")), \
             patch.dict(os.environ, {"KINGDEE_DEV_OPENAPI_ACCESS_TOKEN": "configured"}, clear=True), \
             patch("requests.Session") as session:
            client = session.return_value.__enter__.return_value
            client.post.return_value = Mock(status_code=200, ok=True)
            client.post.return_value.json.return_value = {
                "status": True, "data": {"code": 200, "form": {"formId": "target"}, "entityFields": [{}]},
            }
            self.assertEqual(openapi.get_meta_fields("target")["entityFields"], 1)
            self.assertEqual(client.post.call_count, 1)
            self.assertEqual(client.post.call_args.kwargs["headers"], {"access_token": "configured"})
            client.post.reset_mock()
            client.post.return_value = Mock(status_code=403, ok=False)
            client.post.return_value.json.return_value = {"status": False, "code": "DENIED"}
            with self.assertRaisesRegex(ValueError, "HTTP 403"):
                openapi.get_meta_fields("target")
            self.assertEqual(client.post.call_count, 1)

    def test_list_binding_uses_entity_app_and_its_own_menu(self):
        from operation_routes import list_routes
        entities = {"flow": ("iscb", "iscb"), "template": ("bos", "cts")}
        menus = [
            {"fnumber": "flow", "fappid": "other", "fparams": '{"formId":"other_list"}'},
            {"fnumber": "flow", "fappid": "iscb", "fparams": '{"formId":"flow_tree","billFormId":"flow"}'},
            {"fnumber": "template", "fappid": "cts", "fparams": "  "},
        ]
        self.assertEqual(list_routes(entities, menus), {
            "flow": {"app": "iscb", "form": "flow_tree", "entity": "flow"},
            "template": {"app": "bos", "form": "bos_templatetreelist", "entity": "template"},
        })
        menus.append({"fnumber": "flow", "fappid": "iscb", "fparams": '{"billFormId":"different"}'})
        with self.assertRaisesRegex(ValueError, "业务实体绑定不一致"):
            list_routes(entities, menus)

    def test_dev_platform_and_database_may_use_different_hosts(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            dev = {"meta": {"apiUrl": "https://app.example.invalid/ierp/", "auth": {"accountId": "11"}},
                   "metadataAnalyzer": {"database": {"host": "db.example.invalid"}}}
            prod = {"metadataAnalyzer": {"database": {"host": "prod.example.invalid"}}}
            for label, config in (("dev", dev), ("prod", prod)):
                (project / f"ok-cosmic.{label}.json").write_text(json.dumps(config), encoding="utf-8")
            code = "import sys; sys.path.insert(0,sys.argv[1]); from database import dev_settings; print(dev_settings()[1:])"
            result = subprocess.run([sys.executable, "-c", code, str(ENTRY.with_name("kingdee_dev"))],
                                    env={**os.environ, "KINGDEE_PROJECT_ROOT": str(project)},
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("https://app.example.invalid", result.stdout)

    def test_database_read_does_not_require_platform_login_config(self):
        import database
        config = {"metadataAnalyzer": {"database": {"host": "db.example.invalid"}}}
        connection = unittest.mock.MagicMock()
        helper = unittest.mock.MagicMock()
        helper.validate_config.return_value = (config, [])
        helper.connect_metadata_db.return_value = connection
        with patch.object(database.environment, "selected", "dev"), \
             patch.object(database, "check_environment") as check, \
             patch.object(database, "import_module", return_value=helper), \
             patch.object(database, "platform_settings", side_effect=AssertionError("platform login required")):
            self.assertIs(database.connect_database(), connection)
        check.assert_called_once_with(config)
        connection.set_session.assert_called_once_with(readonly=True)

    def test_help_outside_project_and_reject_same_platform_before_connecting(self):
        with tempfile.TemporaryDirectory(prefix="cosmic test ") as tmp:
            project = Path(tmp) / "project files"
            project.mkdir()
            config = {"meta": {"apiUrl": "https://dev.example.invalid/ierp/", "auth": {"accountId": "11"}},
                      "metadataAnalyzer": {"database": {"host": "dev.example.invalid"}}}
            env = {**os.environ, "KINGDEE_PROJECT_ROOT": str(project)}
            for filename in ("kingdee-platform.py", "kingdee-menu.py", "kingdee-dev.py", "kingdee-dev-menu.py"):
                subprocess.run([sys.executable, str(ENTRY.with_name(filename)), "--help"], cwd=tmp,
                               env=env, capture_output=True, check=True)
            for label in ("dev", "prod"):
                (project / f"ok-cosmic.{label}.json").write_text(json.dumps(config), encoding="utf-8")
            code = "import sys; sys.path.insert(0,sys.argv[1]); from database import dev_settings; dev_settings()"
            run = subprocess.run([sys.executable, "-c", code, str(ENTRY.with_name("kingdee_dev"))],
                                 cwd=tmp, env=env, text=True, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn("站点及数据中心重复", run.stderr)

    def test_bill_check_uses_each_requested_number(self):
        cases = [
            ("present", ["A", "B"], 0), ("present", ["A", "A"], 1),
            ("present", ["B"], 1), ("absent", [], 0), ("absent", ["B"], 1),
            (None, [], 0),
        ]
        for expectation, found, status in cases:
            with self.subTest(expectation=expectation, found=found):
                args = argparse.Namespace(mode="check", form="sample", number=["A", "B"], expect=expectation)
                rows = [{"fnumber": key} for key in found]
                with patch.object(cli, "bill_context", return_value={"form": "sample"}), \
                     patch.object(cli, "bill_rows", return_value=rows), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.bill(args), status)
                evidence = json.loads(output.getvalue())
                if expectation is None:
                    self.assertEqual(evidence, {"form": "sample", "rows": []})
                else:
                    self.assertEqual(evidence["passed"], status == 0)
                    self.assertEqual(evidence["counts"], {k: found.count(k) for k in ("A", "B")})

    def test_prod_reads_and_metadata_transfer_use_the_production_runner(self):
        import environment
        import runner
        import dataintegration
        self.addCleanup(environment.select, "dev")
        for command, mode in [("metadata", "inspect"), ("metadata", "export"), ("metadata", "session"),
                              ("metadata", "import"), ("integration-object", "show-entity"),
                              ("data-integration", "show"), ("template", "show")]:
            environment.check_operation(argparse.Namespace(env="prod", command=command, mode=mode))
        environment.check_operation(argparse.Namespace(env="prod", command="template", mode="list", code=None, form=None))
        with patch.object(runner, "platform_settings", return_value=({}, "https://prod.example.test", "22")), \
             patch.object(runner, "known_browser_user", return_value="202"), \
             patch.object(runner, "browser_executable", return_value="browser"), \
             patch.object(runner, "read_operation_routes", return_value={}), \
             patch.object(runner, "run_native_process", return_value=(0, [{"step": "download-verified"}])) as run, \
             patch.object(dataintegration, "read_plan", return_value={"id": "12", "code": "example"}), \
             patch.object(sys, "argv", [str(ENTRY), "--env", "prod", "data-integration", "export", "example"]):
            self.assertEqual(cli.main(), 0)
            payload = run.call_args.args[1]
            self.assertEqual(payload["context"], {"entity": "isc_data_copy", "id": "12", "code": "example"})
            self.assertEqual(payload["environment"], "prod")
            self.assertEqual(payload["expectedUser"], "202")
            self.assertEqual(payload["origin"], "https://prod.example.test")
            runner.invoke("metadata-export", 20, context={"code": "example"})
            self.assertEqual(run.call_args.args[1]["account"], "22")
            runner.invoke("metadata-session", 20, context={"app_code": "target"})
            self.assertEqual(run.call_args.args[1]["account"], "22")
            runner.invoke("metadata-import", 20, context={"app_code": "target"},
                          path="/approved/package.zip", sha256="verified", expectedFiles=1)
            payload = run.call_args.args[1]
            self.assertEqual(payload["origin"], "https://prod.example.test")
            self.assertEqual(payload["mode"], "metadata-import")
            self.assertEqual(payload["expectedUser"], "202")
            self.assertEqual(payload["sha256"], "verified")
            self.assertEqual(payload["expectedFiles"], 1)
            self.assertEqual(run.call_count, 4)

    def import_fixture(self, name):
        from zipfile import ZipFile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / (name + ".zip")
        with ZipFile(path, "w") as archive:
            archive.writestr(name + ".dym", f"<FormMetadata><Number>{name}</Number></FormMetadata>")
        return path

    def test_release_report_binds_zip_proposal_and_environment_before_upload(self):
        path = self.import_fixture("sample")
        report = path.with_suffix(".json")
        digest = cli.file_sha256(path)
        check = dict(kind="bindings", result="PASS", issues=[], environment="prod", prefix="app.",
                     references=[["sample","app.Form","added"]], commits=["a" * 40], blocked=[],
                     excluded_from_proposal=[], remaining_for_review=["sample"], proposed_sha256={"sample":digest})
        def write(**changes):
            report.write_text(json.dumps(dict(workflow="release", result="PASS", issues=[],
                                              checks=dict(bindings={**check, **changes}))))
        write()
        page = Mock(code="sample", entity={"number":"sample"}, shared=False)
        args = cli.build_parser().parse_args(["--env","prod","metadata","import",str(path),"--release-report",str(report)])
        with patch.object(cli, "read_for_inspection", return_value=(("app","unit"), [page], digest)) as read, \
             patch.object(cli, "portal_context", return_value={"app_code":"app","unit_name":"unit"}), \
             patch.object(cli, "metadata_state", return_value={"form":[]}), patch.object(cli, "emit"), \
             patch.object(cli, "invoke_cli", return_value=[dict(step="import-completed",files=1,failed=0)]) as upload, \
             patch.object(cli, "verify_metadata_pages", return_value=0), patch.object(cli, "invoke") as browser:
            self.assertEqual(0, cli.metadata(args))
            upload.assert_called_once()
            upload.reset_mock()
            for changes in ({"environment":"dev"}, {"result":"BLOCK"}, {"blocked":["parent"]},
                            {"references":[]}, {"references":[None]}, {"commits":["HEAD"]}, {"prefix":"other."},
                            {"proposed_sha256":{"sample":"0"*64}}, {"remaining_for_review":[]},
                            {"remaining_for_review":["other"],"proposed_sha256":{"other":digest}}):
                write(**changes)
                for mode in ("inspect", "import"):
                    args.mode = mode
                    with self.subTest(changes=changes, mode=mode), self.assertRaisesRegex(ValueError,"挂载预检"):
                        cli.metadata(args)
            write()
            read.return_value = (("app","unit"), [page], "b"*64)
            with self.assertRaisesRegex(ValueError,"预检期间"):
                cli.metadata(args)
            report.write_text('{"result":"PASS","result":"BLOCK"}')
            args.transport = "browser"
            with self.assertRaisesRegex(ValueError,"重复字段"):
                cli.metadata(args)
            upload.assert_not_called()
            browser.assert_not_called()

    def test_metadata_import_exit_status_reflects_design_readback(self):
        args = argparse.Namespace(mode="import", zip=self.import_fixture("app_page"), timeout=20, verify_timeout=5, transport="cli")
        page = Mock(code="app_page", entity={"number": "app_page"}, shared=False)
        completed = [{"step": "import-completed", "files": 1, "failed": 0}]
        for status, expected in (("needs_runtime_check", 0), ("readback_mismatch", 1), ("unknown", 1)):
            with self.subTest(status=status), \
                 patch.object(cli, "read_for_inspection", return_value=(("app", "unit"), [page], cli.file_sha256(args.zip))), \
                 patch.object(cli, "portal_context", return_value={"app_code": "app", "unit_name": "unit"}), \
                 patch.object(cli, "metadata_state", return_value={"form": [1]}), \
                 patch.object(cli, "invoke_cli", return_value=completed) as invoke, \
                 patch.object(cli, "invoke", side_effect=AssertionError("CLI must not launch a browser")), \
                 patch.object(cli, "verify_page", return_value={"form": "app_page", "status": status}), \
                 patch.object(cli, "emit") as emit:
                self.assertEqual(cli.metadata(args), expected)
                self.assertEqual(invoke.call_args.args[0], "import")
                self.assertEqual(emit.call_args.args[0]["passed"], expected == 0)
                self.assertEqual(emit.call_args.args[0]["status"], "readback_mismatch" if expected else status)

    def test_metadata_import_requires_this_attempts_summary_even_if_design_already_matches(self):
        args = argparse.Namespace(mode="import", zip=self.import_fixture("app_page"), timeout=20, verify_timeout=5, transport="browser")
        page = Mock(code="app_page", entity={"number": "app_page"}, shared=False)
        completed = {"step": "import-completed", "files": 1, "failed": 0}
        for events in ([{"step": "metadata-session"}, {"step": "uploaded"}],
                       [completed, completed], [{**completed, "files": 2}], [{**completed, "failed": 1}],
                       [{"step": "import-completed", "files": 1}]):
            with self.subTest(events=events), \
                 patch.object(cli, "read_for_inspection", return_value=(("app", "unit"), [page], cli.file_sha256(args.zip))), \
                 patch.object(cli, "portal_context", return_value={"app_code": "app", "unit_name": "unit"}), \
                 patch.object(cli, "metadata_state", return_value={"form": [1]}), \
                 patch.object(cli, "invoke", return_value=events) as invoke, \
                 patch.object(cli, "verify_page", return_value={"status": "needs_runtime_check"}) as verify, \
                 patch.object(cli, "emit") as emit:
                with self.assertRaisesRegex(ValueError, "未确认本次元数据导入"):
                    cli.metadata(args)
                invoke.assert_called_once()
                verify.assert_not_called()
                self.assertEqual([call.args[0]["step"] for call in emit.call_args_list], ["metadata-formula-review", "package-verified"])

    def test_metadata_layout_import_snapshots_external_entity_for_readback(self):
        from packages import Page

        page = Page("layout", {"id": "L"}, {"id": "E", "number": "base"}, shared=True)
        current = {"form": [{"fid": "L"}], "entity": [{"fid": "E", "fversion": 9, "fdata": "<EntityMetadata/>"}]}
        events = [{"step": "import-completed", "files": 1, "failed": 0}]
        args = argparse.Namespace(mode="import", zip=self.import_fixture("layout"), timeout=20, verify_timeout=5, transport="cli")
        with patch.object(cli, "read_for_inspection", return_value=(("app", "unit"), [page], cli.file_sha256(args.zip))), \
             patch.object(cli, "portal_context", return_value={"app_code": "app", "unit_name": "unit"}), \
             patch.object(cli, "metadata_state", return_value=current), patch.object(cli, "emit"), \
             patch.object(cli, "invoke_cli", return_value=events) as invoke, \
             patch.object(cli, "verify_metadata_pages", return_value=0) as verify:
            self.assertEqual(cli.metadata(args), 0)
            observed, = verify.call_args.args[0]
            self.assertEqual(observed.entity["version"], "9")
            self.assertEqual(observed.entity["xml"], ("EntityMetadata", (), "", ()))
            invoke.reset_mock()
            current["entity"][0]["fid"] = "other"
            with self.assertRaisesRegex(ValueError, "共享实体在预检后发生变化"):
                cli.metadata(args)
            invoke.assert_not_called()

    def test_metadata_readback_rejects_incomplete_batches(self):
        good = {"status": "needs_runtime_check"}
        for results in ([], [good, {}], [good, {"status": "readback_mismatch"}]):
            with self.subTest(results=results), patch.object(cli, "verify_page", side_effect=results), \
                 patch.object(cli, "emit") as emit:
                self.assertEqual(cli.verify_metadata_pages(range(len(results)), 0), 1)
                self.assertEqual(emit.call_args.args[0], {"step": "database-verification", "passed": False,
                                                        "status": "readback_mismatch", "pages": results})

    def test_metadata_export_defaults_to_cli_and_checks_exact_form_identity(self):
        from packages import Page

        location = {"app_id": "A", "unit_id": "U", "form_id": "F", "app_code": "app", "unit_name": "unit"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "page.zip"

            def download(_, timeout, archive):
                archive.write_bytes(b"downloaded payload")

            with patch("metadata_export.metadata_location", return_value=location), \
                 patch("metadata_export.export_cli", side_effect=download) as cli_export, \
                 patch("metadata_export.invoke", side_effect=AssertionError("CLI must not launch a browser")), \
                 patch("metadata_export.read_for_inspection") as read, \
                 patch.object(sys, "argv", [str(ENTRY), "--env", "dev", "metadata", "export",
                                           "page", "--output", str(output)]), redirect_stdout(io.StringIO()):
                read.return_value = (("A", "U"), [Page("page", {"id": "wrong"}, {})], "sha")
                with self.assertRaises(SystemExit) as failed:
                    with redirect_stderr(io.StringIO()):
                        cli.main()
                self.assertEqual(failed.exception.code, 1)
                self.assertFalse(output.exists())
                read.return_value = (("A", "U"), [Page("page", {"id": "F"}, {})], "sha")
                self.assertEqual(cli.main(), 0)
                self.assertEqual(output.read_bytes(), b"downloaded payload")
                self.assertEqual(cli_export.call_count, 2)

    def test_metadata_export_rejects_downloads_outside_the_platform_file_service(self):
        from metadata_export import download_metadata_zip

        client = Mock(base="https://example.test/ierp")
        for url in ("https://other.test/ierp/tempfile/download.do", "/ierp/other.do",
                    "https://user@example.test/ierp/tempfile/download.do"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "不属于当前平台文件服务"):
                download_metadata_zip(client, url, Path("unused.zip"), lambda: 5)
        client.session.get.assert_not_called()

    def test_production_table_lookup_does_not_use_entity_or_browser(self):
        import integrationobjects as objects
        import environment
        self.addCleanup(environment.select, environment.selected)
        row = {"id": "9", "state": "S", "properties": 1, "initialized": "1", "entity": "demo@secd"}
        args = [str(ENTRY), "--env", "prod", "integration-object", "show-table", "demo@secd", "--system", "source"]
        with patch.object(sys, "argv", args), patch.object(objects, "invoke") as invoke, \
             patch.object(objects, "cursor") as cursor, patch.object(objects, "route_database", return_value="eip"), \
             redirect_stdout(io.StringIO()):
            query = cursor.return_value.__enter__.return_value
            query.fetchall.return_value = [row]
            self.assertEqual(cli.main(), 0)
            self.assertEqual(query.execute.call_args_list[0].args[1], ("source", "TABLE", "demo@secd"))
            query.fetchall.return_value = [{**row, "state": "Z"}]
            query.__iter__.return_value = []
            self.assertEqual(cli.main(), 1)
            query.__iter__.return_value = [{"fname": "fid"}]
            self.assertEqual(cli.main(), 0)
            query.fetchall.return_value = [{**row, "state": "Z", "properties": 0}]
            self.assertEqual(cli.main(), 1)
            query.fetchall.return_value = [{**row, "state": "F"}]
            self.assertEqual(cli.main(), 1)
            query.fetchall.return_value = [row, row]
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                cli.main()
            invoke.assert_not_called()

    def test_entity_sync_checks_the_same_row_and_requested_property(self):
        import integrationobjects as objects
        row = {"id": "7", "properties": 20, "initialized": "1"}
        args = [str(ENTRY), "integration-object", "sync-entity", "demo", "--system", "source", "--expect-property", "role"]
        with patch.object(sys, "argv", args), patch.object(objects, "integration_entity") as read, \
             patch.object(objects, "invoke") as invoke, patch.object(objects, "cursor") as cursor, \
             patch.object(objects, "route_database", return_value="eip"), redirect_stdout(io.StringIO()):
            query = cursor.return_value.__enter__.return_value
            read.return_value = None
            with self.assertRaises(ValueError):
                objects.run_integration_object(argparse.Namespace(form="demo", system="source", mode="sync-entity",
                                                                 expect_property=["role"], timeout=20))
            invoke.assert_not_called()
            read.return_value = row
            query.__iter__.return_value = []
            self.assertEqual(cli.main(), 1)
            query.__iter__.return_value = [{"fname": "role"}]
            self.assertEqual(cli.main(), 0)
            self.assertEqual(invoke.call_args.args[0], "integration-object-sync-entity")
            read.side_effect = [row, {**row, "id": "8"}]
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                cli.main()

    def test_plan_import_preview_changed_target_and_reexport(self):
        import dataintegration as plans
        import webapi_transfer as transfer
        plan = {"code": "plan", "id": "12"}
        package = {"$entityname": "isc_data_copy", "number": "plan", "id": "12",
                   "mapping_entries": [{"mapping_tar_column": "role"}]}
        item = {"code": "plan", "state": "READY", "operation": "UPDATE", "type": "Plan(isc_data_copy)"}
        preview = {"id": "34", "task": "Task1", "state": "READY", "resources": [item], "references": []}
        done = {**preview, "state": "SUCCESS", "resources": [{**item, "state": "SUCCESS"}]}
        started = [{"step": "data-integration-import-parse-started", "task": "Task1"}]
        with tempfile.TemporaryDirectory() as temp, patch.object(plans, "read_plan", return_value=plan) as read, \
             patch.object(transfer, "route_database", return_value="eip"), patch.object(transfer, "cursor") as cursor, \
             patch.object(transfer, "invoke", return_value=started) as invoke, \
             patch.object(transfer, "wait_import_task", return_value=preview) as wait, \
             patch.object(transfer, "export_integration_resource") as export, redirect_stdout(io.StringIO()):
            path = Path(temp) / "plan.dts"
            path.write_text("(" + json.dumps(package) + ")", encoding="utf-8")
            cursor.return_value.__enter__.return_value.fetchone.return_value = {"fnumber": "plan"}
            args = argparse.Namespace(code="plan", mode="import-dts", file=path, timeout=20, verify_timeout=30,
                                      replace=False, parse_only=False)
            with self.assertRaisesRegex(ValueError, "--replace"):
                plans.run_data_integration(args)
            invoke.assert_not_called()
            args.parse_only = True
            self.assertEqual(plans.run_data_integration(args), 0)
            self.assertEqual(invoke.call_count, 1)
            args.replace, args.parse_only = True, False
            read.side_effect = [plan, {**plan, "remark": "changed"}]
            with self.assertRaisesRegex(ValueError, "发生变化"):
                plans.run_data_integration(args)
            self.assertEqual([call.args[0] for call in invoke.call_args_list], ["data-integration-import-parse"] * 2)
            read.side_effect = None
            wait.side_effect = [preview, done, preview, done]
            export.side_effect = lambda dest, *a, **kw: dest.write_bytes(path.read_bytes())
            self.assertEqual(plans.run_data_integration(args), 0)
            self.assertEqual(invoke.call_args.args[0], "data-integration-import-apply")
            export.side_effect = lambda dest, *a, **kw: dest.write_bytes(path.read_bytes().replace(b"role", b"other"))
            with self.assertRaisesRegex(ValueError, "DTS 与提交配置不一致"):
                plans.run_data_integration(args)

    def test_plan_timeout_can_be_queried_without_reimporting(self):
        import dataintegration
        argv = [str(ENTRY), "data-integration", "import-results", "plan", "--task", "Task1"]
        with patch.object(sys, "argv", argv), patch.object(dataintegration, "webapi_import_results", return_value=0) as results:
            self.assertEqual(cli.main(), 0)
            self.assertEqual(results.call_args.args[0].task, "Task1")
            self.assertEqual(results.call_args.kwargs["entity"], "isc_data_copy")

    def test_changed_import_scope_stops_before_upload(self):
        for approved_count, approved_hash in [(2, "digest"), (1, "previous")]:
            args = argparse.Namespace(mode="import", form="example", xlsx=Path("example.xlsx"), data_row=5,
                                      header_row=3, expect_count=approved_count, expect_sha256=approved_hash)
            with self.subTest(count=approved_count), patch.object(cli, "bill_context", return_value={"numberField": "number"}), \
                 patch.object(cli, "workbook_keys", return_value=({"A": None}, "digest", {"number"})), \
                 patch.object(cli, "invoke") as invoke, self.assertRaises(ValueError):
                cli.bill(args)
            invoke.assert_not_called()

    def test_concurrent_schedule_runs_require_attribution(self):
        args = argparse.Namespace(code="test-plan", timeout=2, verify_timeout=0)
        plan, job = [{"fid": 1, "fjobid": 2}], [{"fid": 2}]
        runs = [{"fid": 10, "ftraceid": "first", "fstatus": "FAILED"},
                {"fid": 11, "ftraceid": "other", "fstatus": "COMPLETED"}]
        for traces, expected in [(["unknown"], None), (["first"], 1), (["other"], 0)]:
            with self.subTest(traces=traces), patch.object(cli, "emit"), \
                 patch.object(cli, "read_resource", side_effect=[plan, job, [], runs]), \
                 patch.object(cli, "invoke", return_value=[{"traceIds": traces}]):
                if expected is None:
                    with self.assertRaisesRegex(ValueError, "无法唯一关联"):
                        cli.schedule_detect(args)
                else:
                    self.assertEqual(cli.schedule_detect(args), expected)


class SharedPageTests(unittest.TestCase):
    MAIN = """<DeployMetadata><Id>F1</Id><Version>7</Version><BizappId>A1</BizappId><BizunitId>U1</BizunitId>
<DesignMetas><DesignFormMeta><Id>F1</Id><Version>7</Version><Number>sales_view</Number>
<BizappId>A1</BizappId><EntityId>E1</EntityId>
<DataXml><FormMetadata><Id>F1</Id><Key>sales_view</Key></FormMetadata></DataXml>
</DesignFormMeta></DesignMetas></DeployMetadata>"""
    LANG = """<DeployMetadata><Id>F1</Id><Version>7</Version><DesignMetas>
<DesignFormMetaL><Id>F1</Id><Number>sales_view</Number><LocaleId>zh_CN</LocaleId>
<DataXml><FormMetadata/></DataXml></DesignFormMetaL></DesignMetas></DeployMetadata>"""
    ENTITY = """<DesignEntityMeta><Id>E1</Id><Version>7</Version><Number>sales_view</Number>
<DataXml><EntityMetadata/></DataXml></DesignEntityMeta>"""
    LOCATION = dict(app_id="A1", unit_id="U1", form_id="F1", code="sales_view", app_code="app", unit_name="unit")

    def setUp(self):
        import environment
        from contextlib import ExitStack

        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(environment, "selected", "dev"))
        self.path = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "page.zip"
        self.bundle()
        self.cursor = stack.enter_context(patch("metadata_export.cursor"))
        self.query = self.cursor.return_value.__enter__.return_value
        self.query.fetchall.return_value = [{"entity_number": "sales"}]

    def bundle(self, main=MAIN, lang=LANG, extra=None):
        from zipfile import ZipFile

        with ZipFile(self.path, "w") as z:
            z.writestr("sales_view.dym", main)
            z.writestr("sales_view.zh_CN.dymx", lang)
            if extra:
                z.writestr(*extra)

    def test_layout_requires_an_existing_target_binding(self):
        from packages import read_package

        with self.assertRaises(ValueError):
            read_package(self.path)
        self.query.fetchall.return_value = []
        with patch.object(cli, "invoke_cli") as invoke, patch.object(cli, "portal_context") as context:
            for mode in ("session", "import"):
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    cli.metadata(argparse.Namespace(mode=mode, zip=self.path))
            invoke.assert_not_called()
            context.assert_not_called()
        self.assertEqual(self.cursor.call_count, 2)

    def test_ordinary_package_is_unchanged(self):
        from packages import read_package

        self.bundle(self.MAIN.replace("</DesignMetas>", self.ENTITY + "</DesignMetas>"))
        expected = read_package(self.path)
        self.assertEqual(cli.read_for_inspection(self.path), expected)
        self.assertIn("xml", expected[1][0].entity)
        self.cursor.assert_not_called()

    def test_inspect_uses_current_readonly_binding(self):
        with patch.object(cli, "portal_context", return_value=self.LOCATION), patch.object(cli, "invoke") as invoke, \
                patch.object(cli, "metadata_state", return_value={"form": [1]}) as state, \
                patch.object(sys, "argv", [str(ENTRY), "metadata", "inspect", str(self.path)]), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(), 0)
            self.assertEqual(json.loads(output.getvalue())["design_present"], {"sales_view": True})
            state.assert_called_once_with("sales_view", "sales")
            invoke.assert_not_called()
        self.cursor.assert_called_once_with()
        sql, args = self.query.execute.call_args.args
        self.assertTrue(sql.strip().startswith("SELECT "))
        self.assertIn("e.fid = f.fentityid", sql)
        self.assertIn("parent.fnumber = e.fnumber AND parent.fentityid = e.fid", sql)
        self.assertIn("LIMIT 2", sql)
        self.assertEqual(sql.count("%s"), len(args))
        self.assertEqual(args, ("sales_view", "F1", "E1", "A1", "U1"))

    def test_design_read_skips_runtime_blobs_only_when_requested(self):
        import database
        with patch.object(database, "cursor"), patch.object(database, "read_state", return_value=[]) as read:
            self.assertEqual(set(database.metadata_state("F1", "E1", design_only=True)), {"form", "entity"})
            self.assertEqual([c.args[1] for c in read.call_args_list], ["t_meta_formdesign", "t_meta_entitydesign"])
            read.reset_mock()
            self.assertEqual(set(database.metadata_state("F1", "E1")),
                             {"form", "entity", "runtime_form", "runtime_entity"})
            self.assertEqual(read.call_count, 4)

    def test_inspect_compares_design_without_exporting_or_claiming_a_shared_entity(self):
        inputs = ["metadata", "inspect", str(self.path)]
        form = dict(fid="F1", fversion=7, fdata="<FormMetadata><Id>F1</Id><Key>sales_view</Key></FormMetadata>")
        entity = dict(fid="E1", fversion=7, fdata="<EntityMetadata/>")
        with patch.object(cli, "portal_context", return_value=self.LOCATION), patch.object(cli, "emit") as emit, \
                patch.object(cli, "metadata_state", return_value={"form": [form], "entity": [entity]}) as state, \
                patch.object(cli, "export_metadata") as export:
            self.assertEqual(cli.main(inputs), 0)
            self.assertNotIn("design_matches", emit.call_args.args[0])
            inputs.append("--compare-design")
            self.assertEqual(cli.main(inputs), 0)
            state.assert_called_with("sales_view", "sales", design_only=True)
            self.assertEqual(emit.call_args.args[0]["design_matches"]["sales_view"], {"form": True, "entity": None})
            self.bundle(self.MAIN.replace("</DesignMetas>", self.ENTITY + "</DesignMetas>"))
            self.assertEqual(cli.main(inputs), 0)
            self.assertEqual(emit.call_args.args[0]["design_matches"]["sales_view"], {"form": True, "entity": True})
            for rows in ([], [form, form], [{**form, "fversion": 8}], [{**form, "fid": "wrong"}],
                         [{**form, "fdata": "<FormMetadata/>"}]):
                state.return_value = {"form": rows, "entity": [entity]}
                self.assertEqual(cli.main(inputs), 1)
                self.assertFalse(emit.call_args.args[0]["design_matches"]["sales_view"]["form"])
            state.return_value = {"form": [form], "entity": []}
            self.assertEqual(cli.main(inputs), 1)
            self.assertFalse(emit.call_args.args[0]["design_matches"]["sales_view"]["entity"])
            export.assert_not_called()

    def test_export_only_publishes_a_verified_download(self):
        from packages import file_sha256

        def download(mode, timeout, **kwargs):
            self.assertEqual(mode, "metadata-export")
            Path(kwargs["output"]).write_bytes(self.path.read_bytes())

        out = self.path.with_name("download.zip")
        args = argparse.Namespace(mode="export", form="sales_view", output=out, timeout=30, transport="browser")
        with patch("metadata_export.metadata_location", return_value=self.LOCATION), \
                patch("metadata_export.invoke", side_effect=download), redirect_stdout(io.StringIO()) as stream:
            self.query.fetchall.return_value = []
            with self.assertRaises(ValueError):
                cli.metadata(args)
            self.assertFalse(out.exists())
            self.query.fetchall.return_value = [{"entity_number": "sales"}]
            self.assertEqual(cli.metadata(args), 0)
            self.assertEqual(out.read_bytes(), self.path.read_bytes())
            self.assertEqual(json.loads(stream.getvalue())["sha256"], file_sha256(out))
            with self.assertRaises(ValueError):
                cli.metadata(args)
            args.output = None
            self.assertEqual(cli.metadata(args), 0)

    def test_browser_exit_only_preserves_a_confirmed_page_download(self):
        from packages import file_sha256

        out = self.path.with_name("confirmed.zip")
        args = argparse.Namespace(mode="export", form="sales_view", output=out, timeout=30, transport="browser")
        verified = dict(step="download-verified", retained=True, bytes=self.path.stat().st_size,
                        sha256=file_sha256(self.path))

        def transfer(_, request, script):
            Path(request["output"]).write_bytes(self.path.read_bytes())
            return 1, events

        with patch("metadata_export.metadata_location", return_value=self.LOCATION), \
             patch("runner.platform_settings", return_value=({}, "https://dev.example.test", "22")), \
             patch("runner.browser_executable", return_value="browser"), \
             patch("runner.known_browser_user", return_value="202"), \
             patch("runner.read_operation_routes", return_value={}), \
             patch("runner.run_native_process", side_effect=transfer) as run, redirect_stdout(io.StringIO()):
            for events in ([], [{"step": "opened"}], [{"error": "other"}, verified],
                           [verified, verified], [verified, {"step": "other"}],
                           [dict(verified, retained=False)], [dict(verified, bytes=1)],
                           [dict(verified, sha256="0" * 64)]):
                with self.subTest(events=events), self.assertRaises(ValueError):
                    cli.metadata(args)
                self.assertFalse(out.exists())
            events = [verified]
            args.output = None
            with self.assertRaises(ValueError):
                cli.metadata(args)
            args.output = out
            args.form = "other"
            with self.assertRaises(ValueError):
                cli.metadata(args)
            self.assertFalse(out.exists())
            args.form = "sales_view"
            run.reset_mock()
            with self.assertRaisesRegex(ValueError, "原包已核验并保留"):
                cli.metadata(args)
            self.assertEqual(out.read_bytes(), self.path.read_bytes())
            with self.assertRaises(ValueError):
                cli.metadata(args)
            run.assert_called_once()

    def test_no_unambiguous_external_owner(self):
        for codes in ([], ["sales", "sales"], [None], [""], ["sales_view"], ["SALES_VIEW"]):
            self.query.fetchall.return_value = [{"entity_number": code} for code in codes]
            with self.subTest(codes=codes), self.assertRaises(ValueError):
                cli.read_for_inspection(self.path)

    def test_bad_scope_identity_or_structure_never_reaches_database(self):
        for key in ("app_id", "form_id", "unit_id", "code"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                cli.read_for_inspection(self.path, {**self.LOCATION, key: "other"})
        for old, new in (("<EntityId>E1</EntityId>", ""), ("E1", "F1"), ("<EntityId>", "<EntityId>X</EntityId><EntityId>"),
                         ("<Id>F1", "<Id>F2"), ("<Version>7", "<Version>8"), ("<BizappId>A1", "<BizappId>A2"),
                         ("<Key>sales_view", "<Key>other"), ("<FormMetadata>", "<FormMetadata><EntityId>other</EntityId>"),
                         ("<DesignMetas>", "<DesignMetas><Other/>"), ("<DataXml>", "<DataXml><Extra/>"),
                         ("<DesignMetas>", "<DesignMetas>" + self.ENTITY * 2)):
            self.bundle(self.MAIN.replace(old, new, 1))
            with self.subTest(old=old), self.assertRaises(ValueError):
                cli.read_for_inspection(self.path)
        for lang in (self.LANG.replace("sales_view", "other"), self.LANG.replace("7", "8"), self.LANG.replace("F1", "F2", 1),
                     self.LANG.replace("DesignFormMetaL", "DesignEntityMetaL"), self.LANG.replace("F1", "F2")):
            self.bundle(lang=lang)
            with self.subTest(lang=lang), self.assertRaises(ValueError):
                cli.read_for_inspection(self.path)
        for extra in (("nested/sales_view.dym", self.MAIN), ("../bad.dym", self.MAIN), ("other.txt", "invalid"),
                      ("other.dym", self.MAIN.replace("sales_view", "other"))):
            self.bundle(extra=extra)
            with self.subTest(extra=extra[0]), self.assertRaises(ValueError):
                cli.read_for_inspection(self.path)
        self.cursor.assert_not_called()
