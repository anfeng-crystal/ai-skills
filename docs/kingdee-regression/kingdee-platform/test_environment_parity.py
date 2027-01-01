"""Exercise both project profiles with real argument parsing and offline I/O boundaries."""
import argparse
from contextlib import ExitStack, nullcontext, redirect_stderr
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from test_platform_cli import ENTRY, cli

import database
import dts_transport
import environment
import openapi
import platform_auth
import runner


spec = importlib.util.spec_from_file_location("parity_menu", ENTRY.with_name("kingdee-menu.py"))
menu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(menu)

LABELS = ("dev", "prod")
ACCOUNTS = {"dev": "110", "prod": "220"}


def argument_value(action, xlsx):
    argv = action.option_strings[:1]
    if action.nargs == 0:
        return argv
    if action.choices:
        value = str(next(iter(action.choices)))
    elif action.type is int:
        value = "1"
    elif action.dest == "xlsx":
        value = str(xlsx)
    else:
        value = "Example"
    count = action.nargs if isinstance(action.nargs, int) else 1
    return [*argv, *([value] * count)]


def parser_cases(parser, xlsx):
    """Enumerate every current leaf and positional mode through the real parser."""
    argv = []
    required_choice = {group._group_actions[0] for group in parser._mutually_exclusive_groups if group.required}
    for index, action in enumerate(parser._actions):
        if isinstance(action, argparse._SubParsersAction):
            for name, command in action.choices.items():
                for args in parser_cases(command, xlsx):
                    yield [*argv, name, *args]
            return
        if not action.required and action not in required_choice:
            continue
        if action.dest == "mode" and not action.option_strings and action.choices:
            rest = [token for trailing in parser._actions[index + 1:]
                    if trailing.required for token in argument_value(trailing, xlsx)]
            for choice in action.choices:
                yield [*argv, choice, *rest]
            return
        argv.extend(argument_value(action, xlsx))
    yield argv


class EnvironmentParityTests(unittest.TestCase):
    def setUp(self):
        with ExitStack() as setup:
            self.project = Path(setup.enter_context(TemporaryDirectory()))
            setup.enter_context(patch.object(environment, "PROJECT_ROOT", self.project))
            setup.enter_context(patch.object(environment, "selected", "dev"))
            setup.enter_context(patch.dict(os.environ, {}, clear=True))
            self.addCleanup(environment.read_profile.cache_clear)
            self.addCleanup(setup.pop_all().close)
        config = self.project / "config"
        config.mkdir()
        for label in LABELS:
            self.write_site(label)
            (config / f"kingdee-cli.{label}.json").write_text(json.dumps({"dbRoutes": {"eip": f"{label}_eip"}}))

    def write_site(self, label, *, origin=None, account=None, db=None):
        if db is None:
            db = {"host": f"{label}-db.invalid", "dbname": f"{label}_meta"}
        config = {"meta": {"apiUrl": origin or f"https://{label}.invalid/ierp",
                           "auth": {"accountId": account or ACCOUNTS[label], "type": "access_token"},
                           "endpoints": {"getMetaFields": f"https://{label}.invalid/ierp/v2/fields"}},
                  "metadataAnalyzer": {"database": db}}
        environment.config_path(label).write_text(json.dumps(config))
        return config

    def test_export_receipt_reuses_only_the_checked_snapshot(self):
        parser = cli.build_parser()
        os.environ.update(KINGDEE_DEV_USERNAME="one", KINGDEE_PROD_USERNAME="one")
        flags = ["--env", "dev", "--export-snapshot", "org1/role1/v3"]
        dest = self.project / "item.zip"
        modes = {"export", "export-zip", "trigger-export", "export-print", "download", "document", "preview"}
        routes = set()

        def transfer(args):
            args.output.write_bytes(b"checked")
            return 0

        def rejected(argv):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                cli.main(argv)
            self.assertEqual(error.exception.code, 1)

        with patch.object(cli, "build_parser", return_value=parser), patch.object(cli, "emit") as emit, \
                patch.object(cli, "dispatch", side_effect=transfer) as send:
            for argv in parser_cases(parser, self.project / "file.xlsx"):
                args = parser.parse_args(argv)
                if getattr(args, "mode", None) not in modes or not hasattr(args, "output"):
                    continue
                if "--output" in argv:
                    argv = argv[:argv.index("--output")]
                argv += ["--output", str(dest)]
                with self.subTest(command=args.command, mode=args.mode):
                    routes.add((args.command, args.mode))
                    send.reset_mock()
                    self.assertEqual(cli.main(flags + argv), 0)
                    self.assertEqual(emit.call_args.args[0]["step"], "export-receipt")
                    reuse = ["--reuse-export", emit.call_args.args[0]["receipt"]]
                    self.assertEqual(cli.main(flags + reuse + argv), 0)
                    self.assertEqual(emit.call_args.args[0]["step"], "export-reused")
                    rejected(flags + argv)
                    rejected(flags[:-1] + ["org2/role1/v3"] + reuse + argv)
                    rejected(flags[:-1] + ["org1/role1/v4"] + reuse + argv)
                    dest.write_bytes(b"changed")
                    rejected(flags + reuse + argv)
                    dest.unlink()
                    rejected(flags + reuse + argv)
                    send.assert_called_once()
            self.assertGreaterEqual(len(routes), 22)
            print(f"Export receipt routes: {len(routes)}")
            send.reset_mock()
            bill = ["bill", "export", "form1", "doc1", "--template", "T1", "--output", str(dest)]
            self.assertEqual(cli.main(flags + bill), 0)
            reuse = ["--reuse-export", emit.call_args.args[0]["receipt"]]
            rejected(flags[:2] + reuse + bill)
            rejected(flags + reuse + bill[:-2])
            rejected(flags + reuse + ["metadata", "export", "form1", "--discard"])
            rejected(flags + reuse + ["service-flow", "export", "A", "--expect-dts", "a.dts", *bill[-2:]])
            rejected(flags + reuse + ["bill", "export", "form1", "doc2", *bill[4:]])
            rejected(flags + reuse + [*bill[:5], "T2", *bill[-2:]])
            rejected(["--env", "prod", *flags[2:], *reuse, *bill])
            with patch.dict(os.environ, KINGDEE_DEV_USERNAME="two"):
                rejected(flags + reuse + bill)
            self.write_site("dev", account="111")
            rejected(flags + reuse + bill)
            self.write_site("dev", origin="https://other.invalid")
            rejected(flags + reuse + bill)
            self.write_site("dev")
            with patch.object(cli, "profile", return_value={"billExportFilters": {"form1": ["other"]}}):
                rejected(flags + reuse + bill)
            self.assertEqual(cli.main(flags + reuse + bill), 0)
            dest.write_bytes(b"")
            rejected(flags + reuse + bill)
            dest.unlink()
            if os.name != "nt":
                dest.symlink_to(self.project / "missing")
                rejected(flags + bill)
                self.assertFalse(dest.exists())
            send.assert_called_once()

    def test_export_log_reuse_scopes_failures_and_inflight(self):
        os.environ["KINGDEE_DEV_USERNAME"] = "one"
        parser = cli.build_parser()
        log, target, alt = (self.project / name for name in ("exports.sqlite", "a.zip", "b.zip"))
        flags = ["--env", "dev", "--export-log", str(log), "--export-snapshot", "role1-v1"]
        first = ["metadata", "export", "main", "--output", str(target)]
        rename = [*first[:-1], str(alt)]

        def rejected(argv):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                cli.main(argv)
            self.assertEqual(error.exception.code, 1)

        def transfer(args):
            rejected(flags + rename)
            args.output.write_bytes(b"checked")
            return 0

        with patch.object(cli, "build_parser", return_value=parser), patch.object(cli, "emit") as emit, \
                patch.object(cli, "dispatch", side_effect=transfer) as send:
            rejected(flags[:-2] + first)
            rejected(flags + ["--reuse-export", "token"] + first)
            rejected(flags + ["metadata", "export", "main", "--discard"])
            rejected(flags + ["service-flow", "export", "item", "--expect-dts", "sample.dts", "--output", "n.dts"])
            self.assertFalse(log.exists())
            self.assertEqual(cli.main(flags + first), 0)
            stamp = emit.call_args.args[0]["receipt"]
            for args in [first, rename]:
                self.assertEqual(cli.main(flags + args), 0)
                self.assertEqual(emit.call_args.args[0], {"step": "export-reused", "receipt": stamp,
                                                         "output": str(target)})
            self.assertFalse(alt.exists())
            self.assertEqual(cli.main(flags[:2] + flags[-2:] + ["--reuse-export", stamp] + first), 0)
            with patch.dict(os.environ, KINGDEE_DEV_USERNAME="two"):
                rejected(flags + first)
            alt.write_bytes(b"other")
            rejected(flags + rename)
            self.assertEqual(alt.read_bytes(), b"other")
            alt.unlink()
            target.write_bytes(b"modified")
            rejected(flags + rename)
            target.unlink()
            rejected(flags + rename)
            self.assertEqual(send.call_count, 1)
            send.side_effect = None
            send.return_value = 1
            v2 = [*flags[:-1], "role1-v2"]
            self.assertEqual(cli.main(v2 + rename), 1)
            rejected(v2 + rename)
            self.assertEqual(send.call_count, 2)

    def test_each_real_argparse_leaf_dispatches_after_environment_selection(self):
        parser = cli.build_parser()
        xlsx = self.project / "candidate.xlsx"
        xlsx.touch()
        probes = []
        cases = list(parser_cases(parser, xlsx))
        self.assertGreaterEqual(len(cases), 120)
        for arguments in cases:
            captured = []
            for label in LABELS:
                real_parse = parser.parse_args

                def bind_handler(argv):
                    args = real_parse(argv)
                    original = getattr(args, "handler", None)

                    def run(parsed):
                        _, site, account = database.platform_settings()
                        captured.append((parsed.command, getattr(parsed, "mode", None), original,
                                         environment.selected, site, account, database.route_database("eip")))
                        return 27

                    args.handler = run
                    return args

                with self.subTest(args=arguments, env=label), patch.object(cli, "build_parser", return_value=parser), \
                        patch.object(parser, "parse_args", side_effect=bind_handler):
                    self.assertEqual(cli.main(["--env", label, *arguments]), 27)
                    self.assertEqual(captured[-1][3:], (label, f"https://{label}.invalid", ACCOUNTS[label], f"{label}_eip"))
            if len(captured) == len(LABELS):
                self.assertEqual(captured[0][:3], captured[1][:3])
                probes.append(captured[0][:2])
        for path in [("bill", "import"), ("service-flow", "disable"), ("data-integration", "import-dts"),
                     ("logs", "watch"), ("resource", None), ("platform-menu", None)]:
            self.assertIn(path, probes)
        print(f"Real argparse leaves: {len(cases)} × {len(LABELS)} configurations")

    def test_native_actions_use_only_the_selected_platform_and_registry(self):
        actions = (
            ("metadata-export", {"code": "Example"}), ("bill-session", {"bill": "Example"}),
            ("bill-import", {"bill": "Example"}), ("bill-export", {"bill": "Example"}),
            ("bill-preview", {"bill": "Example"}), ("template-configure", {"code": "Example"}),
            ("service-flow-create", {"code": "Example"}), ("service-flow-operation", {"operation": "disable"}),
            ("integration-export", {"entity": "isc_apic_webapi"}), ("webapi-import", {"entity": "isc_apic_webapi"}),
            ("schedule-detect", {"code": "Example"}), ("workflow-check", {"code": "Example"}),
            ("form-check", {"form": "Example"}), ("value-rule-cache", {"delete": True}),
        )

        def routes(context, **_):
            return {"database": database.route_database("eip"), "context": context}

        def identity(origin, account):
            self.assertEqual((origin, account), (f"https://{environment.selected}.invalid", ACCOUNTS[environment.selected]))
            return f"{environment.selected}-owner"

        with patch.object(runner, "read_operation_routes", side_effect=routes), \
                patch.object(runner, "known_browser_user", side_effect=identity), \
                patch.object(runner, "browser_executable", return_value="offline"), \
                patch.object(runner, "run_native_process", return_value=(0, [{"step": "receipt"}])) as native:
            for label in LABELS:
                environment.select(label)
                for mode, context in actions:
                    with self.subTest(env=label, mode=mode):
                        self.assertEqual(runner.invoke(mode, 2, context=context), [{"step": "receipt"}])
                        payload = native.call_args.args[1]
                        self.assertEqual((payload["mode"], payload["environment"]), (mode, label))
                        self.assertEqual((payload["origin"], payload["account"], payload["expectedUser"]),
                                         (f"https://{label}.invalid", ACCOUNTS[label], f"{label}-owner"))
                        self.assertEqual(payload["operationRoutes"], {"database": f"{label}_eip", "context": context})

    def test_legacy_menu_parser_and_session_allow_same_targets_and_operations(self):
        cases = [(), ("--open",), ("--preview", "--parent", ""), ("--mount", "--parent", ""),
                 ("--mount-sql", "117", "ABCDEFGHIJKL", "--app", "App", "--parent", ""),
                 ("--remove-sql", "117", "--app", "App", "--parent", "", "--name", "Name"), ("--refresh",)]
        for label in LABELS:
            for flags in cases:
                with self.subTest(env=label, flags=flags), \
                        patch.object(menu, "database_errors", side_effect=nullcontext), \
                        patch.object(menu, "connect_database", return_value=Mock()), \
                        patch.object(menu, "read_plan", return_value={}), \
                        patch.object(sys, "argv", ["kingdee-menu.py", "Example", "--env", label, *flags]), \
                        patch.object(menu, "execute", return_value=0) as execute:
                    self.assertEqual(menu.main(), 0)
                    self.assertEqual((execute.call_args.args[1].env, environment.selected), (label, label))
            with patch.object(menu, "browser_executable", return_value="offline"), \
                    patch.object(menu, "known_browser_user", return_value=f"{label}-owner"), \
                    patch.object(menu, "metadata_cursor", return_value=nullcontext(Mock())), \
                    patch.object(menu, "read_entity_bindings", return_value={"bos_devportal_bizapplist": {"app": label}}), \
                    patch.object(menu.subprocess, "run", return_value=Mock(returncode=0, stdout="", stderr="")) as call:
                for mode in ("open", "mount", "preview", "refresh"):
                    with self.subTest(env=label, mode=mode):
                        self.assertEqual(menu.run_browser({}, mode), 0)
                        raw = call.call_args.kwargs["input"].splitlines()[0]
                        payload = json.loads(raw.removeprefix("const input = ").removesuffix(";"))
                        self.assertEqual((payload["base"], payload["account"], payload["expectedUser"]),
                                         (f"https://{label}.invalid/ierp/", ACCOUNTS[label], f"{label}-owner"))
                        self.assertEqual(payload["mode"], mode)
                        self.assertEqual(payload.get("portalApp"), label if mode == "refresh" else None)

    def test_dts_and_openapi_never_send_the_other_profiles_session_or_token(self):
        for label in LABELS:
            environment.select(label)
            with self.subTest(env=label), patch.object(dts_transport, "menu_parameters", return_value={}), \
                    patch.object(dts_transport, "acquire_platform", return_value=Mock()) as acquire:
                with dts_transport.DtsTransport(5) as transfer:
                    self.assertEqual(transfer.env, label)
                    acquire.assert_called_once_with(f"https://{label}.invalid", ACCOUNTS[label])
                transfer.client.session.close.assert_called_once()
            with patch.dict(os.environ, {f"KINGDEE_{label.upper()}_OPENAPI_ACCESS_TOKEN": f"{label}-token"}), \
                    patch("requests.Session") as session:
                post = session.return_value.__enter__.return_value.post
                post.return_value = Mock(status_code=200, ok=True)
                post.return_value.json.return_value = {
                    "status": True, "data": {"code": 200, "form": {"formId": "Example"}, "entityFields": [{}]},
                }
                self.assertEqual(openapi.get_meta_fields("Example")["entityFields"], 1)
                post.assert_called_once()
                self.assertEqual(post.call_args.args[0], f"https://{label}.invalid/ierp/v2/fields")
                self.assertEqual(post.call_args.kwargs["headers"], {"access_token": f"{label}-token"})

    def test_alias_database_endpoints_separate_port_and_dbname_and_block_overlap(self):
        for dev, prod, same_port in [(5432, "5432", True), (5432, 5433, False)]:
            self.write_site("dev", db={"host": "DB.invalid.", "port": dev, "dbname": "dev_meta"})
            self.write_site("prod", db={"host": "db.invalid", "port": prod, "dbname": "prod_meta"})
            for label in LABELS:
                with self.subTest(env=label, dev=dev, prod=prod), patch.object(database, "import_module") as importer:
                    environment.select(label)
                    config = json.loads(environment.config_path(label).read_text())
                    helper = importer.return_value
                    helper.validate_config.return_value = (config, [])
                    helper.connect_metadata_db.return_value = Mock()
                    dbname = database.route_database("eip")
                    connection = database.connect_database(dbname)
                    helper.validate_config.assert_called_once_with(environment.config_path(label), require_enabled=True)
                    self.assertEqual(helper.connect_metadata_db.call_args.args[0]["metadataAnalyzer"]["database"]["dbname"], dbname)
                    connection.set_session.assert_called_once_with(readonly=True)
                    foreign = "prod_eip" if label == "dev" else "dev_eip"
                    with self.assertRaisesRegex(ValueError, "当前环境"):
                        database.connect_database(foreign)
                    config["metadataAnalyzer"]["database"]["dbname"] = foreign
                    if same_port:
                        with self.assertRaisesRegex(ValueError, "目标重叠"):
                            database.check_environment(config)
                    else:
                        database.check_environment(config)

    def test_dedicated_route_keeps_same_named_databases_distinct(self):
        for label in LABELS:
            environment.select(label)
            profile = environment.profile()
            profile["dbRoutes"] = {"eip": "shared", "other": "shared"}
            for empty in (None, []):
                profile["dbRoutesWithHosts"] = empty
                self.assertIs(type(database.route_database("eip")), str)
            for invalid in ("other_eip", {"eip":True}, [None], ["!"]):
                profile["dbRoutesWithHosts"] = invalid
                with self.assertRaisesRegex(ValueError, "dbRoutesWithHosts"):
                    database.route_database("eip")
            profile["dbRoutesWithHosts"] = ["eip"]
            self.assertIs(type(database.route_database("other")), str)
            route = database.route_database("eip")
            with patch.object(database, "import_module") as importer:
                helper = importer.return_value
                helper.validate_config.side_effect = lambda path, **kw: (json.loads(path.read_text()), [])
                key = f"KINGDEE_{label.upper()}_EIP_DB_HOSTS"
                for value in (None, "", "node.invalid,"):
                    helper.read_dotenv.return_value = {key: value}
                    with self.assertRaisesRegex(ValueError, key):
                        database.connect_database(route)
                helper.connect_metadata_db.assert_not_called()
                helper.read_dotenv.return_value = {key: "a.invalid, b.invalid"}
                conn = database.connect_database(route)
                db = helper.connect_metadata_db.call_args.args[0]["metadataAnalyzer"]["database"]
                self.assertEqual(("shared", "a.invalid,b.invalid"), (db["dbname"], db["host"]))
                conn.set_session.assert_called_once_with(readonly=True)

    def test_same_site_distinct_data_centers_and_same_origin_collision(self):
        self.write_site("dev", origin="https://Shared.invalid:443/ierp", account="110")
        self.write_site("prod", origin="https://shared.invalid/ierp/", account="220")
        for label in LABELS:
            environment.select(label)
            _, site, account = database.platform_settings()
            self.assertEqual((site, account), ("https://shared.invalid", ACCOUNTS[label]))
        self.write_site("prod", origin="https://shared.invalid/ierp/", account="0110")
        for label in LABELS:
            environment.select(label)
            with self.assertRaisesRegex(ValueError, "站点及数据中心重复"):
                database.platform_settings()

    def test_missing_selected_config_has_no_counterpart_fallback(self):
        for label in LABELS:
            with self.subTest(env=label), patch.object(runner, "browser_executable") as browser:
                environment.select(label)
                path = environment.config_path(label)
                original = path.read_text()
                path.unlink()
                config = self.project / "config" / f"kingdee-cli.{label}.json"
                route = config.read_text()
                config.unlink()
                try:
                    with self.assertRaisesRegex(FileNotFoundError, rf"ok-cosmic\.{label}\.json"):
                        runner.invoke("metadata-export", 3)
                    with self.assertRaisesRegex(ValueError, rf"kingdee-cli\.{label}\.json"):
                        database.route_database("eip")
                    browser.assert_not_called()
                finally:
                    path.write_text(original)
                    config.write_text(route)

    def test_site_only_does_not_require_either_database_configuration(self):
        for label in LABELS:
            self.write_site(label, db={"host": None, "port": "invalid"})
        for label in LABELS:
            environment.select(label)
            self.assertEqual(database.platform_settings()[1:], (f"https://{label}.invalid", ACCOUNTS[label]))

    def test_scoped_credentials_task_space_and_explicit_overrides(self):
        for label in LABELS:
            environment.select(label)
            other = "prod" if label == "dev" else "dev"
            with self.subTest(env=label), patch.dict(os.environ, {
                f"KINGDEE_{other.upper()}_TASK_SPACE": "404",
                f"KINGDEE_{other.upper()}_USERNAME": "other-owner",
                f"KINGDEE_{other.upper()}_PASSWORD": "other-secret",
                f"KINGDEE_{label.upper()}_TASK_SPACE": "",
            }):
                self.assertIsNone(environment.task_space())
                self.assertIsNone(platform_auth.platform_credentials(optional=True))
                self.assertEqual(environment.task_space(31), 31)
                key = environment.setting_name("TASK_SPACE")
                os.environ[key] = "22"
                self.assertEqual(environment.task_space(), 22)
                os.environ[environment.setting_name("USERNAME")] = "this-owner"
                os.environ[environment.setting_name("PASSWORD")] = "this-secret"
                username, password = platform_auth.platform_credentials()
                self.assertEqual((username, password()), ("this-owner", "this-secret"))
                for explicit in (environment.setting_name("ISCB_TEST_PASSWORD", other), ""):
                    with self.assertRaisesRegex(ValueError, "凭据变量名"):
                        environment.secret_env_name(explicit, "ISCB_TEST_PASSWORD")
                self.assertEqual(environment.secret_env_name(None, "ISCB_TEST_PASSWORD"),
                                 f"KINGDEE_{label.upper()}_ISCB_TEST_PASSWORD")
                self.assertEqual(environment.secret_env_name("CUSTOM_PASSWORD", "ISCB_TEST_PASSWORD"), "CUSTOM_PASSWORD")
                for invalid in ("0", "bad", str(2 ** 53)):
                    os.environ[key] = invalid
                    with self.assertRaisesRegex(ValueError, "正整数"):
                        environment.task_space()

    def test_both_reject_missing_scope_timeout_missing_workbook_and_unknown_environment(self):
        errors = [("logs", "query", "0123456789abcdef", "--start", "2026-01-01", "--end", "2026-01-02"),
                  ("schedule-detect", "Example", "--timeout", "0"),
                  ("bill", "import", "Example", "absent.xlsx")]
        for label in LABELS:
            for args in errors:
                with self.subTest(env=label, args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                    cli.main(["--env", label, *args])
                self.assertEqual(caught.exception.code, 2)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            cli.main(["--env", "other", "schedule-detect", "Example"])
        self.assertEqual(caught.exception.code, 2)

    def test_monitor_routes_the_same_approved_scope_and_limits(self):
        for label in LABELS:
            environment.select(label)
            args = cli.build_parser().parse_args(["--env", label, "logs", "watch", "0123456789abcdef",
                                                  "--scope", "incident", "--approval-ref", "approval"])
            with self.subTest(env=label), patch.object(runner.subprocess, "run", return_value=Mock(returncode=0)) as child:
                self.assertEqual(runner.monitor_logs(args), 0)
                command = child.call_args.args[0]
                self.assertEqual(command[command.index("--env") + 1], label)
                self.assertEqual(command[command.index("--scope") + 1], "incident")
                self.assertEqual(command[command.index("--approval-ref") + 1], "approval")
                self.assertEqual(command[command.index("--max-total") + 1], str(args.limit))
                args.approval_ref = " "
                with self.assertRaisesRegex(ValueError, "--approval-ref"):
                    runner.monitor_logs(args)
                child.assert_called_once()
