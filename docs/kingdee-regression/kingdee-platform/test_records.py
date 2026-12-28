"""Offline tests for record preflight, persistent identity and reconciliation."""
import argparse
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch


sys.path.insert(0, str((Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee_dev"))
import environment
import records
from records_data import Table
from records_forms import available_entry_row


def prop(name, kind, **extra):
    return {"Name": name, "_Type_": kind, **extra}


class RecordTests(TestCase):
    def setUp(self):
        self.model = SimpleNamespace(
            app="example", form="bill", number="billno", status="billstatus",
            head=Table("t_bill", {"billno": prop("billno", "TextProp"),
                                  "note": prop("note", "TextProp")}),
            entries={"rows": Table("t_bill_rows", {"qty": prop("qty", "IntegerProp"),
                                                  "tool": prop("tool", "BasedataProp", BaseEntityId="tool")})},
            default_status="A", auto=True, route=Mock(), read=Mock(return_value=None),
            has_entries=Mock(return_value=False),
            operations={"newentry": {"parameter": {"entryId": "rows"}}},
        )

    def test_later_invalid_integer_aborts_the_batch_before_any_platform_request(self):
        with (patch.object(records, "native_session") as native,
              self.assertRaisesRegex(ValueError, "第 2 项.*JSON 整数")):
            records.batch_plans(self.model, "new", [
                {"fields": {"note": "first"}, "entries": {"rows": [{"fields": {"qty": 1}}]}},
                {"fields": {"note": "second"}, "entries": {"rows": [{"fields": {"qty": Decimal("0.5")}}]}},
            ])
        native.assert_not_called()

    def test_reference_is_checked_before_open_and_other_bill_lines_are_rejected(self):
        ref = {"id": "2", "number": "T1"}
        batch = [{"fields": {"note": "first"}, "entries": {"rows": [{"fields": {"tool": ref}}]}}]
        with (patch.object(records, "verify_reference", side_effect=ValueError("引用变化")) as verify,
              self.assertRaisesRegex(ValueError, "引用变化")):
            records.batch_plans(self.model, "new", batch)
        verify.assert_called_once_with(self.model.entries["rows"].fields["tool"], ref)
        before = {"entries": {"rows": [{"id": "10", "seq": 1, "fields": {"qty": 4}}]}}
        with self.assertRaisesRegex(ValueError, "不属于该单"):
            records.expected_entries(before, {"rows": [{"id": "11", "fields": {"qty": 6}}]})

    def test_standard_number_is_independently_read_by_real_key_after_save(self):
        with self.assertRaisesRegex(ValueError, "省略 number"):
            records.plan_record(self.model, "new", {"number": "PREVIEW-1", "fields": {"note": "new"}})
        plan = records.plan_record(self.model, "new", {"fields": {"note": "new"}})
        actual = {"id": "11", "number": "SL-000010", "status": "A", "fields": {"note": "new"}, "revision": "9"}
        self.model.read.side_effect = [actual, actual, actual]
        self.assertEqual(plan.verify(), (actual, True))
        self.assertEqual(self.model.read.call_args_list[-2].args[0], {"billno": "SL-000010"})
        self.assertEqual(self.model.read.call_args_list[-1].args[0], {"id": "11"})

    def test_update_guard_observes_database_version_and_delete_checks_orphan_rows(self):
        before = {"id": "11", "number": "SL-000010", "status": "A", "fields": {"note": "old"}, "revision": "9"}
        self.model.read.return_value = before
        plan = records.plan_record(self.model, "delete", {"id": "11", "number": "SL-000010", "status": "A"})
        self.model.read.return_value = dict(before, revision="10")
        with self.assertRaisesRegex(ValueError, "已经变化"):
            plan.guard()
        self.model.read.return_value = None
        self.model.has_entries.return_value = True
        self.assertEqual(plan.verify(), (None, False))
        self.model.has_entries.assert_called_once_with("11")

    def test_only_known_unsaved_default_entry_is_reused(self):
        self.assertIsNone(available_entry_row({"rows": [], "dataindex": {}}))
        self.assertEqual(available_entry_row({"rows": [[0, "0"]], "dataindex": {"rk": 0, "id": 1}}), 0)
        for grid in ({"rows": [[0, "20"]], "dataindex": {"rk": 0, "id": 1}},
                     {"rows": [[0], [1]], "dataindex": {"rk": 0}}):
            with self.assertRaisesRegex(ValueError, "未持久内码"):
                available_entry_row(grid)

    def test_show_uses_the_selected_environment_without_a_login(self):
        for label in ("dev", "prod"):
            args = argparse.Namespace(app="example", form="bill", mode="show", expect="absent", id="42", field=[])
            with (
                patch.object(records, "model_for", return_value=self.model) as model_for,
                patch.object(records, "native_session") as native,
                patch.object(environment, "selected", label),
                redirect_stdout(StringIO()) as output,
            ):
                self.assertEqual(records.run_record(args), 0)
            self.assertEqual(json.loads(output.getvalue())["env"], label)
            model_for.assert_called_once_with("bill", "example")
            native.assert_not_called()

    def detail_case(self):
        from records_forms import RecordForms

        self.model.routes = {"binding": {"app": self.model.app}}
        self.model.read.side_effect = None
        self.model.read.return_value = {
            "id": "11", "number": "X-1", "status": "A", "fields": {"note": "test"}, "revision": "7"}
        plan = records.plan_record(self.model, "delete", {
            "id": "11", "number": "X-1", "status": "A", "expect": {"note": "test"}})
        self.model.route.return_value = ("bar", "remove")
        session = Mock()
        session.open.return_value = {"pageId": "own"}
        data = [{"k": "billno", "v": "X-1"}, {"k": "billstatus", "v": "A"}]
        dialog = {"a": "showConfirm", "p": [{"id": "delete", "msg": "删除该记录后将无法恢复，\r\n确定删除？"}]}
        return RecordForms(session, self.model), plan, data, dialog

    def test_detail_delete_reopens_by_id_and_confirms_only_one_record(self):
        forms, plan, data, dialog = self.detail_case()
        forms.session.action.side_effect = [data, [dialog], []]
        forms.delete_detail(plan)
        forms.session.open.assert_called_once_with({"formId": "bill", "pkId": "11"}, expect_app="example")
        self.assertEqual([call.args[2] for call in forms.session.action.call_args_list],
                         ["loadData", "itemClick", "afterConfirm"])
        self.assertEqual(forms.session.action.call_args.args[3], ["delete", 6, ""])
        forms.session.close_page.assert_called_once_with("own", "example", discard=False)

    def test_detail_delete_rejects_ambiguous_confirmation_changed_identity_and_lock(self):
        for reason in ("number", "state", "id", "revision", "lock", "empty", "unexpected", "two", "unrelated"):
            with self.subTest(reason=reason):
                forms, plan, data, dialog = self.detail_case()
                prompts = [dialog]
                if reason in ("number", "state"):
                    data[int(reason == "state")]["v"] = "mismatch"
                if reason == "id":
                    self.model.read.return_value = dict(plan.before, id="45")
                if reason == "revision":
                    self.model.read.side_effect = [plan.before, plan.before, dict(plan.before, revision="9")]
                if reason == "lock":
                    data.append({"a": "showConfirm", "p": [{"id": "billController_lockedConfirm", "msg": "锁"}]})
                if reason == "empty":
                    prompts = []
                if reason == "unexpected":
                    dialog["p"][0]["msg"] = "删除选中的 2 张单据后将无法恢复，是否确认删除？"
                if reason == "two":
                    prompts *= 2
                if reason == "unrelated":
                    prompts = [{"a": "showConfirm"}, dialog["p"][0]]
                forms.session.action.side_effect = [data, prompts, []]
                with self.assertRaises(ValueError):
                    forms.delete_detail(plan)
                methods = [call.args[2] for call in forms.session.action.call_args_list]
                self.assertNotIn("afterConfirm", methods)
                if reason in ("lock", "number", "id", "state"):
                    self.assertEqual(methods, ["loadData"])
                forms.session.close_page.assert_called_once()

    def test_detail_delete_is_opt_in_and_dry_run_does_not_load_a_session(self):
        parser = argparse.ArgumentParser()
        records.add_records_command(parser.add_subparsers())
        args = ["record", "delete", "bill", "--app", "example", "--input", "one.json"]
        self.assertFalse(parser.parse_args(args).detail)
        args = parser.parse_args(args + ["--detail"])
        _, plan, *_ = self.detail_case()
        with (patch.object(records, "model_for", return_value=self.model),
              patch.object(records, "load_batch", return_value=[plan.row]),
              patch.object(records, "native_session") as session,
              redirect_stdout(StringIO()) as output):
            self.assertEqual(records.run_record(args), 0)
        self.assertEqual(json.loads(output.getvalue())["via"], "detail")
        session.assert_not_called()

    def test_time_limit_still_allows_bounded_cleanup_but_never_another_write(self):
        from records_session import NativeSession

        known = {"id": "continue_close", "msg": "检测到您有更改内容，是否不保存直接退出？若不保存，将丢失这些更改。"}
        for discard, prompts, count in [(True, [known], 2), (False, [known], 1), (True, [known, known], 1),
                                        (True, [dict(known, id="billController_lockedConfirm")], 1),
                                        (True, [dict(known, msg="是否强制退出？")], 1)]:
            client = Mock()
            client.action.side_effect = [prompts, []]
            session = NativeSession(client, "test", 0)
            session.close_page("own", "example", discard=discard)
            with self.assertRaisesRegex(ValueError, "时限"):
                session.action("own", "", "itemClick")
            self.assertEqual(client.action.call_count, count)
            self.assertEqual(client.action.call_args_list[0].args[:3], ("own", "", "close"))
            self.assertLessEqual(client.timeout, 6)
            self.assertGreater(client.timeout, 0)
            if count == 2:
                self.assertEqual(client.action.call_args.args[2:4], ("afterConfirm", ["continue_close", 6, ""]))

    def test_opening_number_is_reported_separately_from_saved_number(self):
        from records_forms import RecordForms

        forms, _, *_ = self.detail_case()
        self.model.routes["binding"]["form"] = "list"
        grid = {"dataindex": {"bill_id": 0, "billno": 1}, "rows": []}
        loaded = [{"k": "billno", "v": "OPEN-1"}]
        with (patch("records_forms.form_id", return_value="editor"), patch.object(forms, "save") as save):
            forms.session.action.side_effect = [[grid], [], loaded]
            plan = SimpleNamespace(mode="new")
            self.assertEqual(forms.execute(plan), "OPEN-1")
            save.assert_called_once_with("editor", loaded, plan)
            forms.session.action.side_effect = [[grid], [], []]
            self.assertIsNone(forms.execute(plan))
            self.assertEqual(save.call_count, 2)
            self.assertEqual(forms.session.close_page.call_count, 4)
