"""Offline CLI regression tests. No project SDK or platform is loaded."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
DECLARATIONS = """declare namespace $ {
    namespace kd.demo {
        // showConfirm(fake: number): never;
        interface View$ {
            showConfirm(msg: string): void;
            showConfirm<T>(
                msg: T, cb: (s: T) => void
            ): boolean;
            showConfirmLater(): never;
        }
        interface View_S { queryOne(filter: string): View; }
        interface View_C { new(): View; }
        interface Plugin$ { afterBindData(e: EventObject): void; }
        interface Listener$ { afterBindData(e: AfterBindDataEvent): void; }
    }
    namespace kd.other { interface View$ { showConfirm(): number; } }
}
"""


class SdkLookupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "form sdk.d.ts"
        self.file.write_text(DECLARATIONS, encoding="utf-8-sig")

    def invoke(self, *cmd, status=0):
        p = subprocess.run(cmd, capture_output=True, cwd=self.root, encoding="utf-8")
        self.assertEqual(p.returncode, status, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return p

    def method(self, *args, status=0):
        return self.invoke(sys.executable, SCRIPTS / "sdk-method.py", self.file, *args, status=status)

    def test_overloads_are_ordered_exact_and_qualified(self):
        rows = json.loads(self.method("showConfirm", "--owner", "kd.demo.View").stdout)
        self.assertEqual([r["line"] for r in rows], [5, 6])
        self.assertEqual(rows[0]["declaring_type"], "$.kd.demo.View$")
        self.assertIn("cb: (s: T) => void", rows[1]["signature"])
        self.assertEqual(len(json.loads(self.method("showConfirm", "--owner", "View").stdout)), 3)

    def test_large_file_line_numbers_and_same_line_order(self):
        self.file.write_text("\n" * 71000 + "interface V { go(a: 1): void; go(a: 2): void; }", encoding="utf-8")
        rows = json.loads(self.method("go").stdout)
        self.assertEqual([(r["line"], r["signature"]) for r in rows],
                         [(71001, "go(a: 1): void"), (71001, "go(a: 2): void")])

    def test_same_hook_on_distinct_types(self):
        rows = json.loads(self.method("afterBindData").stdout)
        self.assertEqual([(r["declaring_type"], r["signature"]) for r in rows], [
            ("$.kd.demo.Plugin$", "afterBindData(e: EventObject): void"),
            ("$.kd.demo.Listener$", "afterBindData(e: AfterBindDataEvent): void")])

    def test_static_and_constructor_preserve_raw_owner(self):
        for name, suffix in [("queryOne", "_S"), ("new", "_C")]:
            with self.subTest(name=name):
                row, = json.loads(self.method(name, "--owner", "View").stdout)
                self.assertEqual(row["declaring_type"], "$.kd.demo.View" + suffix)

    def test_unknown_owner_and_prefix_are_not_guessed(self):
        for args in [("showConfirm", "--owner", "Child"), ("show",), ("show.*",)]:
            self.assertEqual(json.loads(self.method(*args, status=1).stdout), [])

    def test_missing_or_corrupt_input_cannot_pass_as_empty_results(self):
        self.file.write_text("interface Foo { valid(): void; broken(", encoding="utf-8")
        self.assertIn(".d.ts", self.method("valid", status=2).stderr)
        self.file.unlink()
        self.assertIn(".d.ts", self.method("valid", status=2).stderr)

    def test_type_and_package_compatibility(self):
        def lookup(*args, status=0):
            return self.invoke("node", SCRIPTS / "sdk-type.mjs", *args, status=status).stdout
        rows = json.loads(lookup("IFormView"))
        self.assertEqual(rows, json.loads(lookup("kd.bos.form.IFormView")))
        self.assertEqual(rows[0]["file"], "@cosmic/bos-core/kd/bos/form.d.ts")
        self.assertTrue(json.loads(lookup("--package", "@cosmic/bos-core")))
        self.assertEqual(json.loads(lookup("MissingTypeDEMO", status=1)), [])
        self.assertIn("--package", lookup("--help"))
        lookup("--packages", status=2)


if __name__ == "__main__":
    unittest.main()
