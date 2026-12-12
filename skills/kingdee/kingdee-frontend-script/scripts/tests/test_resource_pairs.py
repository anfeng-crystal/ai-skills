"""Regression cases for page resource identity and designer CSS."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validate_frontend import validate_css, validate_javascript, validate_path


class ResourcePairs(unittest.TestCase):
    def js(self, source, partial=False):
        warnings = []
        issues = validate_javascript(source, 'index_m.js', warnings=warnings)
        self.assertEqual(bool(warnings), partial, warnings)
        return [(i.code, i.line) for i in issues]

    def css(self, source):
        return [(i.code, i.line) for i in validate_css(source, 'custom.css')]

    def test_event_target_handler_and_capture_must_match(self):
        add = "window.addEventListener('click', this.open, {passive:true, capture:true});\n"
        for args in ("document.removeEventListener('click', this.open, true)",
                     "window.removeEventListener('click', this.close, true)",
                     "window.removeEventListener('click', this.open)"):
            with self.subTest(args=args):
                self.assertEqual(self.js(add + args), [('JS001', 1)])
        self.assertEqual(self.js(add + "window.removeEventListener('click', this.open, true)"), [])

    def test_one_removal_does_not_clear_every_handler(self):
        js = """const note="node.removeEventListener('click', b)";
node.addEventListener('click', a);
node.addEventListener('click', b);
node.removeEventListener('click', a, false);"""
        self.assertEqual(self.js(js), [('JS001', 3)])

    def test_optional_listener_call_keeps_the_event_name(self):
        self.assertEqual(self.js("window.addEventListener?.('click', cb);"), [('JS001', 1)])

    def test_js_line_terminators_preserve_diagnostic_locations(self):
        for separator in ("\r", "\r\n", "\n", "\u2028", "\u2029"):
            with self.subTest(separator=separator):
                self.assertEqual(self.js("const x=1;" + separator + "setInterval(tick,1);"), [('JS002', 2)])

    def test_complex_pairs_require_review(self):
        for expr in ['getNode().{op}EventListener("tap", handler)',
                     'btn.{op}EventListener("tap", getHandler())',
                     'btn.{op}EventListener("tap", callback, options)']:
            with self.subTest(expr=expr):
                src = ';'.join(expr.format(op=op) for op in ('add', 'remove'))
                self.assertEqual(self.js(src, partial=True), [])

    def test_timer_uses_corresponding_reference(self):
        page = "this.tick = window.setInterval(a, 1);\nconst second = setInterval(b, 2);\n"
        self.assertEqual(self.js(page + 'clearInterval(this.tick);'), [('JS002', 2)])
        self.assertEqual(self.js(page + 'clearInterval(second);'), [('JS002', 1)])
        self.assertEqual(self.js(page + 'clearInterval(second); window.clearInterval(this.tick);'), [])

    def test_origin_assignment_does_not_read_message_source(self):
        src = "window.addEventListener('message', cb); window.removeEventListener('message', cb);"
        self.assertEqual(self.js(src + "const origin = '*';"), [('JS004', 1)])
        self.assertEqual(self.js(src + "const cb = e => { e.origin = '*'; };"), [('JS004', 1)])
        self.assertEqual(self.js(src + 'const cb = msg => allowed.has(msg.origin);'), [])
        self.assertEqual(self.js(src + 'const cb = e => e.origin === trusted;'), [])

    def test_css_does_not_treat_data_and_names_as_syntax(self):
        css = r'''$ .themeColorSwatch[data-title="$.link"] {content:"$.box themeColor";
            --themeColor-x: url(/assets/$.icon-themeColor.png);color:'themeColor';}
            $ .icon\$.small {color:red;}'''
        self.assertEqual(self.css(css), [])

    def test_theme_named_field_or_asset_is_not_a_color(self):
        css = '$ [data-code="themeColor"] { background-image: url("themeColor"); }'
        self.assertEqual(self.css(css), [])

    def test_inline_at_rules_and_double_quoted_theme(self):
        css = '''/* note */
$ {color:'themeColor';} @supports (display:grid) { $.cell {color:"themeColor";} }'''
        self.assertEqual(self.css(css), [('CSS001', 2), ('CSS002', 2), ('CSS003', 2)])

    def test_server_script_directory_cannot_pass_as_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'server.ts').write_text('class Plugin {}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'no supported'):
                validate_path(Path(folder))


if __name__ == '__main__':
    unittest.main()
