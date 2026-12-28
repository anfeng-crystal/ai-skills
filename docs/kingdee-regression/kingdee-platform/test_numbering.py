"""Offline checks for environment parity, single-shot native operations and scoped cleanup."""
import argparse
from contextlib import ExitStack, nullcontext, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str((Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee_dev"))
import environment
import numbering as cli
import numbering_native as native
import numbering_state as state


def rule():
    return {"id": "r=12", "number": "n+15", "name": "测试规则", "object": "test_bill",
            "creator": "42", "modifier": "42", "created": "2025-01-01", "revision": "13",
            "enabled": "1", "status": "C", "preset": "0", "separator": "-", "renumber": "0",
            "editable": "0", "preview": "1", "zero_fill": "1", "extend_length": "0", "orgs": [],
            "conditional": False, "segmented": False, "conditions": False, "referenced": False,
            "parts": [{"seq": 0, "kind": "1", "value": "SL", "separated": "0", "grouped": "0"},
                      {"seq": 1, "kind": "16", "initial": 1, "digits": 6, "step": 1,
                       "separator": "-", "separated": "1", "grouped": "0"}]}


def serial(kind="max"):
    return {"kind": kind, "id": "s_" + kind, "rule_id": "r=12", "value": 0 if kind == "max" else 12,
            "creator": "42", "segment": "", "basis": "_split_", "revision": "15"}


class NumberingTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.log = stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(patch.object(environment, "selected", "dev"))
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.receipt = self.tmp / "receipt.json"
        self.target = {"app": "test_app", "form": "test_bill", "entity_id": "entity_1",
                       "app_id": "app_1", "route": "biz", "table": "t_test", "eligible": True}
        self.client = Mock(user_id="42")
        self.session = stack.enter_context(patch.object(cli, "native_session", return_value=nullcontext(self.client)))
        self.page = stack.enter_context(patch.object(cli, "RuleList")).return_value
        self.target_info = stack.enter_context(patch.object(cli, "target_info", return_value=self.target))
        self.rules = stack.enter_context(patch.object(cli, "read_rules", return_value=[]))
        self.serials = stack.enter_context(patch.object(cli, "read_serials", return_value=[]))
        self.empty = stack.enter_context(patch.object(cli, "require_empty_target"))
        self.deleted = stack.enter_context(patch.object(cli, "verify_deleted", return_value=True))
        self.settings = stack.enter_context(patch.object(cli.database, "platform_settings", create=True,
                                                        return_value=({}, "https://host.invalid", "dc1")))
        p = argparse.ArgumentParser()
        p.add_argument("--env", default="dev")
        cli.add_numbering_command(p.add_subparsers(dest="command", required=True))
        self.parser = p

    def args(self, mode, *options):
        return self.parser.parse_args(["numbering", mode, "--app", "test_app", "--form", "test_bill", *options])

    def create_args(self, *options, prefix="SL"):
        return self.args("create", "--name", "测试规则", "--prefix", prefix, *options)

    def cleanup_args(self, mode, *options):
        return self.args(mode, "--rule-id", "r=12", "--rule-number", "n+15",
                         "--receipt", str(self.receipt), *options)

    def register(self):
        r = dict(rule(), enabled="0")
        self.receipt.write_text(json.dumps(cli.registration(self.target, r)))
        self.rules.return_value = [r]
        return r

    def test_selected_environment_uses_the_same_inspect_and_binds_cleanup_to_its_endpoint(self):
        for label in ("dev", "prod"):
            args = self.args("inspect")
            args.env = label
            environment.select(label)
            self.assertEqual(args.handler(args), 0)
            self.assertEqual(json.loads(self.log.getvalue().splitlines()[-1])["env"], label)
        self.assertEqual(self.target_info.call_count, 2)
        self.settings.side_effect = [({}, "https://dev.invalid", "1"), ({}, "https://prod.invalid", "2")]
        first = cli.registration(self.target, rule())
        second = cli.registration(self.target, rule())
        self.assertNotEqual(first["binding"], second["binding"])
        self.session.assert_not_called()

    def test_missing_create_response_keeps_a_pending_receipt_and_never_replays(self):
        save = Mock(side_effect=ValueError("请求未确认"))
        self.page.prepare.return_value = ("n+15", save)
        self.rules.side_effect = [[], [], []]
        with self.assertRaisesRegex(ValueError, "原生新增规则"):
            cli.run(self.create_args("--apply", "--receipt", str(self.receipt)))
        save.assert_called_once_with()
        self.assertEqual(json.loads(self.receipt.read_text())["state"], "pending")

    def test_five_previews_allocate_no_business_numbers_or_receipt(self):
        for prefix in ["SL", "CK", "ZJ", "GH", "PD"]:
            args = self.create_args("--receipt", str(self.receipt), prefix=prefix)
            self.assertEqual(args.handler(args), 0)
            p = json.loads(self.log.getvalue().splitlines()[-1])
            self.assertEqual(p["example"], prefix + "-000001")
            self.assertFalse(p["rule"]["editable"])
            self.assertFalse(p["rule"]["renumber"])
        self.session.assert_not_called()
        self.assertFalse(self.receipt.exists())

    def test_empty_separator_and_nondefault_step(self):
        args = self.create_args("--separator", "", "--digits", "3", "--initial", "7", "--step", "3",
                                "--editable", "--renumber-on-edit")
        spec, example = cli.rule_spec(args, self.target)
        self.assertEqual((example, spec["step"], spec["editable"], spec["renumber"]), ("SL007", 3, True, True))

    def test_invalid_spec_stops_before_session(self):
        for options in (("--digits", "0"), ("--digits", "26"), ("--step", "-1"), ("--initial", "0"),
                        ("--digits", "3", "--initial", "1000"), ("--separator", "/"),
                        ("--prefix", " !"), ("--prefix", "坏!"), ("--name", " ")):
            with self.subTest(options=options), self.assertRaises(ValueError):
                cli.run(self.create_args("--apply", *options))
        self.target["number_limit"] = 8
        with self.assertRaisesRegex(ValueError, "长度"):
            cli.run(self.create_args("--apply"))
        self.session.assert_not_called()

    def test_inspect_names_preserves_order_scope_and_unresolved_rows(self):
        rows = [{"name": "商户", "code": "seller"}, {"name": "客户", "code": "cust_a"},
                {"name": "客户", "code": "cust_b"}, {"name": "订单", "code": "order"}]
        target = dict(self.target, code_number="true", selector_code="1")
        self.target_info.side_effect = [ValueError("版本不一致"), target]
        self.rules.return_value = [rule()]
        with patch.object(cli, "system_database", return_value="sys"), patch.object(cli.database, "cursor") as cursor:
            query = cursor.return_value.__enter__.return_value
            orphan = dict(name="未知编码规则", id="r2", object="legacy", status="C", enabled="1")
            query.fetchall.side_effect = [rows, [orphan]]
            options = ["商户", "未知", "客户", "订单"]
            args = self.parser.parse_args(["numbering", "inspect", "--app", "test_app", "--names", *options])
            self.assertEqual(1, cli.run(args))
        self.assertEqual(("test_app", options), query.execute.call_args_list[0].args[1])
        result = [json.loads(line) for line in self.log.getvalue().splitlines()]
        self.assertEqual(options, [x["name"] for x in result])
        self.assertEqual([orphan], result[1]["unverifiedRules"])
        self.assertEqual([], result[2]["unverifiedRules"])
        self.assertNotIn("rules", result[1])
        self.assertEqual(["unavailable", "missing", "ambiguous", "read"], [x["status"] for x in result])
        self.assertEqual("r=12", result[-1]["rules"][0]["id"])
        self.assertEqual(2, self.target_info.call_count)
        self.session.assert_not_called()

    def test_inspect_names_disallows_blank_duplicate_and_native(self):
        for flags in (["  "], ["a", " a "], ["a", "--native"], ["a", "--rule-id", "x"]):
            args = self.parser.parse_args(["numbering", "inspect", "--app", "test_app", "--names", *flags])
            with self.assertRaises(ValueError):
                cli.run(args)
        self.session.assert_not_called()

    def test_selector_conditions_and_duplicate_rules(self):
        self.target["eligible"] = False
        with self.assertRaisesRegex(ValueError, "CodeNumber"):
            cli.run(self.create_args("--apply"))
        self.target["eligible"] = True
        self.rules.return_value = [dict(rule(), enabled="0", orgs=[{"id": "3", "include_sub": "1"}])]
        with self.assertRaisesRegex(ValueError, "已有规则"):
            cli.run(self.create_args("--apply"))
        cli.run(self.args("inspect", "--org-id", "4"))
        self.assertIn("needs_hierarchy_check", self.log.getvalue())
        self.assertEqual(cli.org_match(rule(), "3"), "global")
        self.assertEqual(cli.org_match(self.rules.return_value[0], "3"), "direct")
        self.assertEqual(cli.org_match({"orgs": [{"id": "2", "include_sub": "0"}]}, "3"), "other")
        self.session.assert_not_called()

    def test_registration_and_complete_roundtrip(self):
        save = Mock()
        self.page.prepare.return_value = ("n+15", save)
        self.rules.side_effect = [[], [], [rule()]]
        cli.run(self.create_args("--apply", "--receipt", str(self.receipt)))
        save.assert_called_once_with()
        self.assertEqual(json.loads(self.receipt.read_text())["id"], "r=12")
        self.assertNotIn("creator", self.log.getvalue())
        self.assertNotIn("host.invalid", self.log.getvalue())
        self.rules.side_effect = None
        with self.assertRaisesRegex(ValueError, "回执路径"):
            cli.run(self.create_args("--apply", "--receipt", str(self.receipt)))
        save.assert_called_once()

    def test_created_rule_must_match_persisted_step_and_edit_flags(self):
        args = self.create_args()
        spec, _ = cli.rule_spec(args, self.target)
        for key in ("renumber", "editable", "enabled", "extend_length", "zero_fill", "preview", "separator"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                cli.check_created(dict(rule(), **{key: "x"}), args.form, spec)
        actual = rule()
        actual["parts"][1]["step"] = 2
        with self.assertRaises(ValueError):
            cli.check_created(actual, args.form, spec)

    def test_activation_is_idempotent_and_no_retry_after_uncertain_disable(self):
        self.rules.return_value = [rule()]
        opts = ["--rule-id", "r=12", "--rule-number", "n+15", "--apply"]
        self.assertEqual(cli.run(self.args("enable", *opts)), 0)
        self.session.assert_not_called()
        self.page.set_enabled.side_effect = ValueError("超时")
        with self.assertRaisesRegex(ValueError, "勿重放"):
            cli.run(self.args("disable", *opts))
        self.page.set_enabled.assert_called_once_with(False)
        self.assertIn("numbering-unconfirmed", self.log.getvalue())

    def test_no_shared_existing_or_wrong_target_cleanup(self):
        r = self.register()
        options = self.cleanup_args("delete", "--apply")
        for changes in ({"enabled": "1"}, {"orgs": [{"id": "7"}]}, {"preset": "1"}, {"segmented": True},
                        {"referenced": True}, {"conditions": True}, {"conditional": True}, {"object": "other"},
                        {"creator": "9"}, {"id": "foreign"}, {"number": "foreign"}):
            self.rules.return_value = [dict(r, **changes)]
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                cli.run(options)
        self.rules.return_value = [r, dict(r, id="two")]
        with self.assertRaisesRegex(ValueError, "独占"):
            cli.run(options)
        self.rules.return_value = [r]
        self.target["entity_id"] = "recreated"
        with self.assertRaisesRegex(ValueError, "回执"):
            cli.run(options)
        self.session.assert_not_called()

    def test_nonempty_business_table_and_wrong_user_block_cleanup(self):
        self.register()
        args = self.cleanup_args("delete", "--apply")
        self.empty.side_effect = ValueError("有业务单据")
        with self.assertRaisesRegex(ValueError, "业务单据"):
            cli.run(args)
        self.session.assert_not_called()
        self.empty.side_effect = None
        self.client.user_id = "99"
        with self.assertRaisesRegex(ValueError, "创建人"):
            cli.run(args)
        self.page.delete.assert_not_called()

    def test_no_cascade_or_wrong_sequence_id(self):
        self.register()
        self.serials.return_value = [serial(), serial("gap")]
        with self.assertRaisesRegex(ValueError, "断号"):
            cli.run(self.cleanup_args("delete", "--apply"))
        with self.assertRaisesRegex(ValueError, "断号"):
            cli.run(self.cleanup_args("clear", "--max-id", "s_max", "--apply"))
        for changes in ({"id": "foreign"}, {"rule_id": "other"}, {"creator": "other"},
                        {"basis": "other"}, {"segment": "x"}):
            self.serials.return_value = [dict(serial(), **changes)]
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                cli.run(self.cleanup_args("clear", "--max-id", "s_max", "--apply"))
        self.session.assert_not_called()

    def test_exact_gap_then_maximum_then_rule_deletion(self):
        r = self.register()
        self.page.delete.side_effect = lambda recheck, selected: recheck()
        for kind, before, after in (("gap", [serial("gap"), serial()], [serial()]), ("max", [serial()], [])):
            self.serials.side_effect = [before, before, after]
            self.assertEqual(cli.run(self.cleanup_args("clear", "--" + kind + "-id", "s_" + kind, "--apply")), 0)
            self.assertEqual(self.page.delete.call_args.args[1], serial(kind))
        self.serials.side_effect = None
        self.rules.side_effect = [[r], [r], []]
        self.assertEqual(cli.run(self.cleanup_args("delete", "--apply")), 0)
        self.deleted.assert_called_once_with("r=12")

    def test_db_zero_and_native_displayed_number_are_separate(self):
        self.rules.return_value = [rule()]
        self.serials.return_value = [serial()]
        self.page.serial_grid.side_effect = [("p", {}), ("q", {"s_max": (1, 19)})]
        cli.run(self.args("inspect", "--rule-id", "r=12", "--native"))
        a, b = map(json.loads, self.log.getvalue().splitlines())
        self.assertEqual(a["rules"][0]["serials"][0]["value"], 0)
        self.assertEqual(b["serials"][0]["displayed"], 19)

    def test_delete_prompt_exact_match_and_preconfirm_recheck(self):
        prompt = {"id": "delete_confirm", "msg": "删除选中的1条记录后将无法恢复\r\n确定要删除该记录吗？"}
        self.assertEqual(native.deletion_confirmation([prompt], rule=True), ["delete_confirm", 6, ""])
        for bad in ([], [prompt, prompt], [dict(prompt, id="wrong")],
                    [dict(prompt, msg=prompt["msg"].replace("1", "2"))], [dict(prompt, msg="确定?")]):
            with self.assertRaises(ValueError):
                native.deletion_confirmation(bad, rule=True)
        page = native.RuleList.__new__(native.RuleList)
        page.page, page.post = "p", [{}, []]
        page.toolbar, page.act = Mock(return_value=[prompt]), Mock()
        recheck = Mock(side_effect=[None, ValueError("并发")])
        with self.assertRaisesRegex(ValueError, "并发"):
            page.delete(recheck)
        page.act.assert_not_called()

    def test_runtime_selector_does_not_override_explicit_design_false(self):
        row = {"app_id": "app_1", "entity_id": "entity_1", "all_users": "0", "storage": "t_test",
               "runtime": json.dumps({"BizAppNumber": "test_app", "Name": "test_bill", "Alias": "T_TEST"}),
               "number_key": "billno", "model": "BillFormModel", "template": "0", "selector_code": "1"}
        xml = ("<EntityMetadata><Items><BillEntity><TableName>t_test</TableName><BusinessControl>"
               "<BusinessControl><CodeNumber>{}</CodeNumber></BusinessControl></BusinessControl>"
               "</BillEntity></Items></EntityMetadata>")
        with patch.object(state, "cursor") as cursor:
            for control, selector, expect in (("false", "1", False), ("true", "0", False), ("true", "1", True)):
                cursor.return_value.__enter__.return_value.fetchall.return_value = [
                    dict(row, design=xml.format(control), selector_code=selector)]
                self.assertEqual(state.target_info("test_app", "test_bill")["eligible"], expect)


if __name__ == "__main__":
    unittest.main()
