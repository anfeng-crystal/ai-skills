"""Runtime caption resolution must never mutate menus or click an ambiguous target."""
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch


ENTRY = (Path(__file__).resolve().parents[3] / "skills" / "kingdee" / "kingdee-platform") / "scripts" / "kingdee-menu.py"
spec = importlib.util.spec_from_file_location("menu_lookup_cli", ENTRY)
menu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(menu)


class MenuLookupTest(unittest.TestCase):
    def setUp(self):
        self.app = dict(code="app", runtime_id="a", name="应用", runtime_visible="1")
        self.group = dict(id="g", parent_id="a", name="报表", form="")
        self.item = dict(id="m", parent_id="g", name="付款", form="pay")

    def run_menu(self, argv, rows):
        db = MagicMock()
        cur = db.cursor.return_value.__enter__.return_value
        cur.fetchall.side_effect = [[self.app], rows]
        with patch.object(sys, "argv", ["menu", *argv]), patch.object(menu, "connect_database", return_value=db), \
                patch.object(menu, "run_browser", return_value=0) as browser, \
                redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
            try:
                code = menu.main()
            except SystemExit as e:
                code = e.code
        return code, output.getvalue(), browser, cur

    def test_exact_runtime_label_and_route(self):
        code, text, browser, cur = self.run_menu(
            ["--lookup", "付款", "--app", "app", "--parent", "报表", "--open", "--task-space", "9"],
            [self.group, self.item, dict(self.item, id="other", parent_id="a")])
        self.assertEqual(0, code)
        self.assertEqual(["付款", "app"], cur.execute.call_args_list[1].args[1])
        self.assertIn("应用 → 报表 → 付款", text)
        browser.assert_called_once()
        plan, mode, target = browser.call_args.args
        self.assertEqual(("pay", "open", "m", 9),
                         (plan["form"]["code"], mode, target["id"], browser.call_args.kwargs["task_space"]))

    def test_duplicate_or_invalid_path_never_opens(self):
        for rows in ([self.group, self.item, dict(self.item, id="dupe")], [self.item],
                     [self.group, dict(self.item, name="付款单")], []):
            with self.subTest(rows=rows):
                code, _, browser, _ = self.run_menu(["--lookup", "付款", "--open"], rows)
                self.assertEqual(1, code)
                browser.assert_not_called()
        self.app["runtime_visible"] = "0"
        code, _, browser, _ = self.run_menu(["--lookup", "付款", "--open"], [self.group, self.item])
        self.assertEqual(1, code)
        browser.assert_not_called()

    def test_read_only_and_no_label_interpolation(self):
        name = "工单's %_"
        code, text, browser, cur = self.run_menu(["--lookup", name], [self.group, dict(self.item, name=name)])
        self.assertEqual(0, code)
        self.assertIn("pay", text)
        browser.assert_not_called()
        self.assertNotIn(name, cur.execute.call_args_list[1].args[0])
        self.assertEqual([name], cur.execute.call_args_list[1].args[1])
        for flags in (["--mount"], ["--preview"], ["--refresh"], ["--name", "付款"], ["--mount-sql", "1", "2"]):
            code, _, browser, cur = self.run_menu(["--lookup", "付款", *flags], [])
            self.assertEqual(2, code)
            cur.execute.assert_not_called()
            browser.assert_not_called()
