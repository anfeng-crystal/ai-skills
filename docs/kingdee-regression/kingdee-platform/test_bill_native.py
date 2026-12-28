import argparse
from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch
from zipfile import ZipFile

from test_platform_cli import cli

import bill_native
import environment


FORM = "sample_bill"
CTX = {"form": FORM, "app": "sample", "name": "测试单据", "numberField": "billno"}
ROUTES = {FORM: {"binding": {"app": "sample-route", "form": "bos_list", "entity": FORM},
                 "operations": {"importdata": True, "exportlist_expt": True, "printpreview": True},
                 "list": {"toolbarap": {"importdata": ["importdata"]}},
                 "form": {"tbmain": {"bar_print": ["printpreview"]}}}}


def win(form, page):
    return [{"formId": form, "pageId": page}]


def grid(code="X1", id="99"):
    return [{"dataindex": {f"{FORM}_id": 1, "billno": 2}, "rows": [[0, id, code]]}]


def excel():
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
        archive.writestr("[Content_Types].xml", "<Types/>")
    return output.getvalue()


class NativeBillTests(unittest.TestCase):
    def session(self, responses, label="dev"):
        current = MagicMock(origin=f"https://{label}.invalid", base=f"https://{label}.invalid/ierp",
                            csrf="csrf", timeout=5)
        current.open.return_value = {"pageId": "record"}

        def action(page, control, method, args, *_, **kwargs):
            if method == "close":
                return []
            command = args[1] if method == "itemClick" else method
            return responses[(page, control, command)]

        def call(page, control, method, args=None, *rest, **kwargs):
            return action(page, control, method, args, *rest, **kwargs)

        current.action.side_effect = call
        return current

    def run_path(self, mode, current, context, **kwargs):
        emit = Mock()
        with patch.object(bill_native, "read_operation_routes", return_value=ROUTES), \
                patch.object(bill_native, "native_session", return_value=nullcontext(current)) as session:
            bill_native.invoke_bill_cli(mode, 20, context=context, emit=emit, **kwargs)
            session.assert_called_once_with(20)
        return emit

    def test_session_and_import_bind_wizard_then_upload_and_verify(self):
        responses = {
            ("record", "", "loadData"): grid(),
            ("record", "toolbarap", "importdata"): win("bos_importstart", "wizard"),
            ("wizard", "", "loadData"): [{"k": "title", "v": "测试单据"}],
            ("wizard", "btnupload", "beforeUpload"): [],
            ("wizard", "btnupload", "upload"): [],
            ("wizard", "btnok", "click"): win("bos_importing", "progress"),
            ("progress", "", "loadData"): [{"k": "notice", "v": "全部数据导入成功，共1条"}],
        }
        for label in ("dev", "prod"):
            with self.subTest(env=label), TemporaryDirectory() as temp:
                current = self.session(responses, label)
                self.run_path("session", current, CTX)
                current.session.post.assert_not_called()
                self.assertFalse(any(call.args[1] == "btnok" for call in current.action.call_args_list))
                content = excel()
                xlsx = Path(temp) / "test.xlsx"
                xlsx.write_bytes(content)
                reply = current.session.post.return_value.__enter__.return_value
                reply.status_code = 200
                reply.json.return_value = {"url": "staged", "size": len(content)}
                guard = Mock()
                emit = self.run_path("import", current, dict(CTX, importMode="new", expectedCount=1, allNew=True),
                                     path=xlsx, digest=sha256(content).hexdigest(), guard=guard)
                guard.assert_called_once_with()
                current.open.assert_called_with({"formId": "bos_list", "billFormId": FORM, "type": "list"},
                                                expect_app="sample-route")
                upload = current.session.post.call_args
                self.assertEqual(upload.args[0], f"https://{label}.invalid/ierp/attachment/upload.do?suffix=.xlsx")
                self.assertFalse(upload.kwargs["allow_redirects"])
                self.assertEqual(upload.kwargs["data"], {"url": "test.xlsx", "appId": "sample", "fId": FORM, "pageId": "wizard"})
                self.assertEqual(emit.call_args.args[0]["reportedCount"], 1)

    def test_export_and_preview_publish_valid_native_files_and_reject_other_scope(self):
        export_route = "form/export.do?file=1"
        pdf_route = "api/print/download.do?file=1"
        responses = {
            ("record", "", "loadData"): grid() + [{"k": "billno", "v": "X1"}],
            ("record", "filtercontainerap", "commonSearch"): grid(),
            ("record", "toolbarap", "exportlist_expt"): [{"a": "showConfirm", "id": "ExportListConfirmCallBack",
                                                         "msg": "将导出1条数据", "callbackValue": "token"}],
            ("record", "", "afterConfirm"): win("bos_exportdataprogress", "progress"),
            ("progress", "", "loadData"): [{"a": "download", "p": [export_route]}],
            ("record", "tbmain", "printpreview"): win("bos_printpreview", "preview"),
            ("preview", "", "loadData"): [{"k": "iframeap", "v": pdf_route}],
        }
        for mode, route, kind, file in (("export", export_route, "xlsx", excel()),
                                        ("preview", pdf_route, "pdf", b"%PDF-1.7\n%%EOF")):
            for label in ("dev", "prod"):
                with self.subTest(mode=mode, env=label), TemporaryDirectory() as temp:
                    current = self.session(responses, label)
                    reply = current.session.get.return_value.__enter__.return_value
                    reply.status_code = 200
                    reply.iter_content.return_value = [file]
                    target = Path(temp) / f"verified.{kind}"
                    emit = self.run_path(mode, current, dict(CTX, id="99", number="X1", filters=[]), output=target)
                    self.assertEqual(target.read_bytes(), file)
                    self.assertEqual(emit.call_args.args[0]["sha256"], sha256(file).hexdigest())
                    current.session.get.assert_called_once_with(
                        f"https://{label}.invalid/ierp/{route}", stream=True, timeout=5, allow_redirects=False)

        for patch_response, message in [
            ({("record", "filtercontainerap", "commonSearch"): grid(id="88")}, "持久主键"),
            ({("record", "toolbarap", "exportlist_expt"): [{"id": "ExportListConfirmCallBack", "msg": "导出2条"}]}, "一张单据"),
            ({("progress", "", "loadData"): [{"a": "download", "p": ["https://foreign.invalid/ierp/form/export.do"]}]},
             "已知下载入口"),
        ]:
            current = self.session({**responses, **patch_response})
            with self.subTest(response=patch_response), self.assertRaisesRegex(ValueError, message):
                self.run_path("export", current, dict(CTX, id="99", number="X1", filters=[]))
            current.session.get.assert_not_called()

    def test_import_prevents_stale_file_wrong_scope_partial_results_and_ambiguous_progress(self):
        responses = {
            ("record", "", "loadData"): grid(),
            ("record", "toolbarap", "importdata"): win("bos_importstart", "wizard"),
            ("wizard", "", "loadData"): [{"k": "title", "v": "测试单据"}],
            ("wizard", "btnupload", "beforeUpload"): [],
            ("wizard", "btnupload", "upload"): [],
            ("wizard", "", "updateValue"): [],
            ("wizard", "btnok", "click"): win("bos_importing", "progress"),
            ("progress", "", "loadData"): [{"percent": 100}],
        }
        with TemporaryDirectory() as temp:
            file = Path(temp) / "test.xlsx"
            file.write_bytes(b"fixture")
            digest = sha256(file.read_bytes()).hexdigest()
            context = dict(CTX, importMode="override", keyField="billno", allNew=False, expectedCount=1)
            current = self.session(responses)
            with self.assertRaisesRegex(ValueError, "预检后发生变化"):
                self.run_path("import", current, context, path=file, digest="bad")
            current.session.post.assert_not_called()

            for progress, guard_error, message in [
                ([{"percent": 100}], None, "更新或覆盖批次"),
                ([{"k": "notice", "v": "部分数据导入成功"}], None, "失败或跳过"),
                ([{"k": "notice", "v": "全部数据导入成功，共2条"}], None, "条数"),
                ([{"percent": 100}], ValueError("预检后发生变化"), "预检后发生变化"),
            ]:
                current = self.session({**responses, ("progress", "", "loadData"): progress})
                reply = current.session.post.return_value.__enter__.return_value
                reply.status_code = 200
                reply.json.return_value = {"url": "staged"}
                guard = Mock(side_effect=guard_error)
                with self.subTest(progress=progress, guard_error=guard_error), self.assertRaisesRegex(ValueError, message):
                    self.run_path("import", current, context, path=file, digest=digest, guard=guard)
                self.assertEqual(any(call.args[1] == "btnok" for call in current.action.call_args_list), guard_error is None)

    def test_both_cli_profiles_default_native_and_browser_requires_explicit_choice(self):
        for label in ("dev", "prod"):
            for flags, browser in (([], False), (["--transport", "cli"], False),
                                   (["--transport", "browser"], True), (["--task-space", "9"], True)):
                with self.subTest(env=label, flags=flags), patch.object(environment, "selected", "dev"), \
                        patch.object(cli, "bill_context", return_value=CTX), \
                        patch.object(cli, "invoke_bill_cli") as native, patch.object(cli, "invoke") as fallback:
                    self.assertEqual(cli.main(["--env", label, "bill", "session", FORM, *flags]), 0)
                    self.assertEqual(environment.selected, label)
                    self.assertEqual(native.call_count, int(not browser))
                    self.assertEqual(fallback.call_count, int(browser))
            with self.assertRaisesRegex(ValueError, "--transport cli"):
                cli.bill_transport(argparse.Namespace(mode="session", transport="cli", task_space=9), CTX)

    def test_cli_import_requires_independent_business_readback_after_native_receipt(self):
        import io
        from contextlib import redirect_stdout
        from openpyxl import Workbook

        with TemporaryDirectory() as temp:
            target = Path(temp) / "input.xlsx"
            book = Workbook()
            book.active["A1"] = f"测试单据 # {FORM}"
            book.active["A3"], book.active["B3"] = "billno", "name.zh_CN"
            book.active["A5"], book.active["B5"] = "X1", "单据样本"
            book.save(target)
            book.close()
            ctx = dict(CTX, database="isolated_db")
            for label in ("dev", "prod"):
                for persisted, code in (([], 1), ([{"fid": 5, "fnumber": "X1", "fname": "单据样本"}], 0)):
                    with self.subTest(env=label, expected=code), patch.object(environment, "selected", "dev"), \
                            patch.object(cli, "bill_context", return_value=ctx.copy()), \
                            patch.object(cli, "bill_rows", side_effect=[[], [], persisted]) as check, \
                            patch.object(cli, "invoke_bill_cli", side_effect=lambda *_, guard, **__: guard()) as invoke, \
                            redirect_stdout(io.StringIO()) as output:
                        self.assertEqual(cli.main(["--env", label, "bill", "import", FORM, str(target),
                                                   "--expect-count", "1", "--verify-timeout", "0"]), code)
                        self.assertEqual(check.call_count, 3)
                        self.assertEqual(invoke.call_args.kwargs["digest"], sha256(target.read_bytes()).hexdigest())
                        self.assertIn('"passed": ' + ("true" if code == 0 else "false"), output.getvalue())
