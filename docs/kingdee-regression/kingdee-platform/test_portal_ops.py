"""Offline coverage of native portal guards and deployment identity."""
import argparse
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch


scripts = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts"
sys.path[:0] = [str(scripts / "kingdee_dev"), str(scripts)]
import environment
import portal_menus
import portal_ops
import portal_scripts
import records_session


class PortalTests(TestCase):
    app = {"id": "A1", "code": "example", "name": "专项应用", "cloud": "业务云", "cloud_code": "BIZ",
           "cloud_id": "B1", "creator": "7", "all_users": "0", "runtime_all_users": "0",
           "status": "1", "runtime_status": "1", "visible": "1", "runtime_visible": "1", "version": "v1",
           "route": "biz", "groups": [], "menu_count": 0, "user_type": "1", "isv": "demo"}
    group = {"id": "G1", "code": "sample", "name": "分组"}

    def test_application_wrong_snapshot_and_confirmation_do_not_submit(self):
        portal = Mock()
        portal.client.user_id = "7"
        action = argparse.Namespace(mode="enable", app="example", id="A1", revision="v1", apply=True)
        portal.child.return_value = ("modal", [{"k": "message", "text": "确认要禁用“专项应用”吗？"}])
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "确认文案"):
            portal_ops.change_application(portal, action, self.app)
        portal.click.assert_not_called()
        action.revision = "v0"
        portal.reset_mock()
        with self.assertRaisesRegex(ValueError, "版本"):
            portal_ops.change_application(portal, action, self.app)
        portal.app_list.assert_not_called()

    def test_native_package_checks_scope_and_exact_artifact(self):
        text = """<DeployScript><Scripts><KScript><id>abc01234</id><number>sample</number>
          <scriptname>脚本</scriptname><scripttype>4</scripttype><bizappid>A1</bizappid><bizunitid>G1</bizunitid>
          <isv>demo</isv><classname>@cosmic/BIZ/example/sample.ts</classname><enginetype>1</enginetype>
          <scriptmodule>@cosmic/BIZ</scriptmodule><context><![CDATA[let a = 0;]]></context>
          <compile><![CDATA[[native body]]]></compile><srcmap/></KScript></Scripts><BOSVersion>7.0</BOSVersion>
          </DeployScript>"""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.ks"
            path.write_text(text)
            spec, data = portal_scripts.script_package(path, self.app, self.group, "sample")
            self.assertEqual(data, text.encode())
            self.assertEqual((spec["id"], spec["name"], spec["map_sha256"]), ("abc01234", "脚本", None))
            self.assertEqual(spec["source_sha256"], portal_scripts.digest("let a = 0;"))
            for modified in (text.replace("<bizappid>A1", "<bizappid>A2"), text.replace("sample.ts", "other.ts"),
                             text.replace("<id>abc01234", "<id>def56789</id><id>abc01234"),
                             "<!DOCTYPE z>" + text):
                with self.subTest(modified=modified[:80]), self.assertRaises(ValueError):
                    path.write_text(modified)
                    portal_scripts.script_package(path, self.app, self.group, "sample")

    def test_batch_previews_then_rechecks_revision_and_recovers_lost_reply(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            entries = []
            app = dict(self.app, groups=[self.group])
            rows = {}
            for number in ("desktop", "mobile", "other"):
                raw = f"""<DeployScript><Scripts><KScript><id>app{number}</id><number>{number}</number>
                 <scriptname>脚本</scriptname><scripttype>4</scripttype><bizappid>A1</bizappid><bizunitid>G1</bizunitid>
                 <isv>demo</isv><classname>@cosmic/BIZ/example/{number}.ts</classname><enginetype>1</enginetype>
                 <scriptmodule>@cosmic/BIZ</scriptmodule><context>let a = 0</context><compile>compiled</compile>
                 <srcmap>AAAA</srcmap><creater_id>7</creater_id><modifier_id>7</modifier_id>
                 </KScript></Scripts><BOSVersion>7.0</BOSVersion></DeployScript>"""
                path = root / (number + ".ks")
                path.write_text(raw)
                spec, _ = portal_scripts.script_package(path, app, self.group, number)
                rows[number] = dict(spec, modified="r1", creator="7", pages=[],
                                    bindings=dict(status="bound", sha256="a"*64))
                entries.append(dict(path=path.name, number=number))
            initial = rows["mobile"]["compiled_sha256"]
            rows["mobile"]["compiled_sha256"] = "b"*64
            rows["other"]["map_sha256"] = "c"*64
            args = argparse.Namespace(app="example", cloud=app["cloud"], group="sample", timeout=10,
                                      path=root / "list.json", apply=False)
            portal = Mock()
            portal.client.user_id = "7"
            portal.child.return_value = ("page", [])
            def clicked(*unused):
                rows["mobile"] = dict(rows["mobile"], compiled_sha256=initial, modified="r2")
                raise OSError("reply lost")
            portal.click.side_effect = clicked

            def invoke(expected):
                args.path.write_text(json.dumps(entries))
                out = StringIO()
                with redirect_stdout(out):
                    self.assertEqual(expected, portal_scripts.batch_script(args))
                return [json.loads(s) for s in out.getvalue().splitlines()]

            with (patch.object(portal_scripts, "read_app", return_value=app),
                  patch.object(portal_scripts, "script_state", side_effect=lambda n, **kw: rows[n]),
                  patch.object(portal_scripts, "session", return_value=nullcontext(portal)),
                  patch.object(portal_scripts, "ensure_owner"),
                  patch.object(portal_scripts, "open_script_manager"),
                  patch.object(portal_scripts, "values", return_value={"importposition": self.group["name"]}),
                  patch.object(portal_scripts, "upload_script") as upload):
                original = invoke(0)
                previews = [r for r in original if r["step"] == "script-batch-preview"]
                self.assertEqual(["unchanged", "update", "update"], [r["action"] for r in previews])
                self.assertEqual(["compiled_sha256"], previews[1]["changed"])
                self.assertEqual(["map_sha256"], previews[2]["changed"])
                args.apply = True
                invoke(1)
                upload.assert_not_called()
                for entry, row in zip(entries, previews):
                    entry["preview"] = row["preview"]
                rows["other"]["bindings"]["sha256"] = "d"*64
                receipts = invoke(1)
                read, = [r for r in receipts if r["step"] == "script-import-readback"]
                self.assertTrue(read["passed"])
                self.assertFalse(read["response_received"])
                self.assertEqual("r2", read["script"]["modified"])
                self.assertEqual(["other"], [r["number"] for r in receipts if r["step"] == "script-batch-blocked"])
                rows["other"]["bindings"]["sha256"] = "a"*64
                rows["other"]["modified"] = "r3"
                invoke(1)
                portal.click.assert_called_once()
                entries.append(entries[0])
                with self.assertRaisesRegex(ValueError, "重复"):
                    invoke(1)
                entries.pop()
                entries[0]["path"] = "../other.ks"
                with self.assertRaisesRegex(ValueError, "目录"):
                    invoke(1)

    def test_verified_menu_requires_both_layers_and_exact_path_identity(self):
        plan = {"target": {"path": ["应用", "组", "菜单"]}, "form": {"parameter_type": "ListShowParameter"}}
        node = {"path": ["组", "菜单"], "path_visible": True, "id": "m1", "parameter_type": "ListShowParameter"}
        plan.update(design=[node], runtime=[node.copy()])
        self.assertEqual(portal_menus.verified_menu(plan), (node, node))
        plan["runtime"][0]["id"] = "m2"
        with self.assertRaisesRegex(ValueError, "不一致"):
            portal_menus.verified_menu(plan)

    def test_mobile_workbench_preview_preserves_native_bindings_and_scope(self):
        menu = import_module("kingdee-menu")
        args = argparse.Namespace(mode="preview", app=self.app["code"], cloud=self.app["cloud"],
                                  form="workbench", parent="", name=None, sequence=None, timeout=20)
        form = {"code": args.form, "id": "F1", "name": "移动工作台", "app": args.app,
                "model": "MobileFormModel", "enabled": True, "published": True}
        portal = Mock()
        portal.client.user_id = self.app["creator"]
        portal.child_form.return_value = ("editor", [])
        portal.update.side_effect = lambda _, fields: [{"k": key, "v": value} for key, value in fields.items()]
        query = Mock()

        def rows(sql, params):
            if sql == menu.FORM_SQL:
                query.fetchall.return_value = [form]
            elif sql == menu.APP_SQL:
                query.fetchall.return_value = [dict(self.app, code=params[0], cloud_name=self.app["cloud"],
                                                      design="<BizApp />", runtime_id="R1")]
            else:
                assert sql == menu.RUNTIME_SQL
                query.fetchall.return_value = []

        query.execute.side_effect = rows
        with (
            patch.object(portal_menus, "read_app", return_value=self.app),
            patch.object(portal_menus, "cursor", return_value=nullcontext(query)),
            patch.object(portal_menus, "session", return_value=nullcontext(portal)),
            patch.object(portal_menus, "menu_tree", return_value=("tree", [])),
            patch.object(portal_menus, "select_tree", return_value=([], [])),
            patch.object(portal_menus, "pick_form", return_value={}) as pick,
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(portal_menus.run_menu(args), 0)
            self.assertEqual(pick.call_args.args[3]["page_mode"], "移动表单")
            portal.update.assert_called_once_with("editor", {
                "menuname": {"zh_CN": form["name"]}, "menuseq": 1, "parametertype": "MobileFormShowParameter",
            })
            portal.click.assert_called_once_with("tree", "btnnewson", [])
            for changes, message in (({"app": "other"}, "自身的表单"), ({"published": False}, "已发布"),
                                     ({"model": "MobileBillFormModel"}, "打开类型")):
                with self.subTest(changes=changes), patch.dict(form, changes), self.assertRaisesRegex(ValueError, message):
                    portal_menus.run_menu(args)
            portal.client.user_id = "8"
            with self.assertRaises(ValueError):
                portal_menus.run_menu(args)
            self.assertEqual(pick.call_count, 1)
            self.assertEqual(portal.update.call_count, 1)

    def test_mobile_workbench_cannot_use_sql_mount(self):
        menu = import_module("kingdee-menu")
        conn = MagicMock()
        args = argparse.Namespace(app=self.app["code"], mount_sql=("11", "12"))
        plan = {"form": {"parameter_type": "MobileFormShowParameter"}, "target": {}}
        with (
            patch.object(menu, "lock_app"),
            patch.object(menu, "inspect", return_value=plan),
            patch.object(menu, "write_app_xml") as write,
            self.assertRaisesRegex(ValueError, "原生菜单编辑器"),
        ):
            menu.sql_mount(conn, args)
        write.assert_not_called()
        conn.cursor.return_value.__enter__.return_value.execute.assert_not_called()

    def test_native_session_never_uses_the_other_environment_or_reauthenticates(self):
        for label in ("dev", "prod"):
            with (
                self.subTest(label=label),
                patch.object(environment, "selected", label),
                patch.object(records_session.database, "platform_settings",
                             return_value=({}, f"https://{label}.invalid", f"{label}-dc")),
                patch.object(records_session, "platform_credentials", return_value=("operator", Mock())),
                patch.object(records_session, "session_module") as module,
                patch.object(records_session, "acquire_platform") as acquire,
            ):
                client = module.return_value.reuse.return_value
                client.session = nullcontext()
                with records_session.native_session(20) as native:
                    native.open({"formId": "example"})
                    other = "prod" if label == "dev" else "dev"
                    with patch.object(environment, "selected", other), self.assertRaisesRegex(ValueError, "不能切换"):
                        native.open({"formId": "example"})
                module.return_value.reuse.assert_called_once_with(f"https://{label}.invalid", f"{label}-dc", "operator")
                client.open.assert_called_once_with({"formId": "example"})
                acquire.assert_not_called()

    def test_app_and_script_queries_emit_the_selected_environment(self):
        args = argparse.Namespace(mode="show", app="example", cloud="业务云", group="sample", number="sample",
                                  expect="absent")
        for label in ("dev", "prod"):
            with (
                self.subTest(label=label),
                patch.object(environment, "selected", label),
                patch.object(portal_ops, "read_app", return_value=self.app),
                patch.object(portal_scripts, "read_app", return_value=dict(self.app, groups=[self.group])),
                patch.object(portal_scripts, "script_state", return_value=None),
                redirect_stdout(StringIO()) as log,
            ):
                self.assertEqual(portal_ops.run_portal(args), 0)
                self.assertEqual(portal_scripts.run_script(args), 0)
            self.assertEqual([json.loads(line)["env"] for line in log.getvalue().splitlines()], [label, label])
