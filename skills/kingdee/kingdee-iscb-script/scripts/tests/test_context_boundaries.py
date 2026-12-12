"""Public CLI contract and lexical context regressions. No external services."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import iscb_skill_validator as validator


class ContextBoundaryTests(unittest.TestCase):
    def codes(self, script, mode="engine"):
        payload = validator.check_script(script, mode)
        return {item["code"] for item in payload["findings"]}

    def test_locals_and_labels_are_not_platform_inputs(self):
        for script in [
            "var src=3; var tar=src+1; return tar;",
            "function f(param, cn) {return param+cn;} return f(1,2);",
            "var f = param -> param+1; return f(2);",
            "var f = (src, tar) -> src+tar; return f(2,1);",
            "var x={src:1,tar:2}; return x.src+x.tar;",
            'var obj={"cn":1}; return obj. // comment\n cn;',
            "var row={}; return row.MetaSchemaResource;",
        ]:
            with self.subTest(script=script):
                self.assertEqual(set(), self.codes(script))
                self.assertEqual(set(), self.codes(script, "platform"))

    def test_external_value_is_not_hidden_by_a_key_or_prior_binding(self):
        for script in [
            "function f(src) { return src; } return f(src);",
            "var f=param -> param; return f(param);",
            "var x={src:src}; return x;",
            "var x={src:1}; return x.src+tar;",
            "{var cn=1;} return cn;",
            "return flag ? src : 1;",
            "return $src;",
            "return MetaSchemaResource;",
        ]:
            with self.subTest(script=script):
                self.assertIn("external-resource", self.codes(script))
                self.assertIn("platform-reference-only", self.codes(script, "platform"))

    def test_platform_checks_apply_only_to_real_global_calls(self):
        for script in [
            "function bizQuery(x) { return x; } return bizQuery('alias');",
            "function invokeOpenApi(param) {return param;} return invokeOpenApi(1);",
            "var o={}; return o.bizQuery('alias');",
            "var o={}; return o.queryOpenApi();",
        ]:
            with self.subTest(script=script):
                self.assertTrue(self.codes(script, "platform") <= {"unverified-member-method"})
        self.assertIn("deprecated-platform-api", self.codes("return queryOpenApi();", "platform"))

    def test_bizquery_diagnostic_omits_the_connection_literal(self):
        result = validator.check_script("return bizQuery( // fixture\n 'FAKE_ALIAS', obj, fields, filters);", "platform")
        self.assertEqual("fail", result["status"])
        self.assertIn("bizquery-string-connection", {f["code"] for f in result["findings"]})
        self.assertNotIn("FAKE_ALIAS", json.dumps(result))

    def test_hmac_checks_respect_receiver_and_call_boundaries(self):
        self.assertIn("hmac-string-args", self.codes('Hash . HmacSHA256 ("a", // comment\n "b");'))
        for script in [
            'var Hash={}; Hash.HmacSHA256("a", "b");',
            'var o={}; o.Hash.HmacSHA256("a", "b");',
            'Hash.HmacSHA256("a", data); other("a","b");',
        ]:
            self.assertNotIn("hmac-string-args", self.codes(script))

    def test_mapping_delimiters_in_text_do_not_change_profile(self):
        for script in ['return "a::b";', 'return 2; // split(;)::join(,)', '"::"']:
            self.assertEqual(set(), self.codes(script))
        self.assertIn("mapping-expression-profile", self.codes("split(;)::join(,)"))

    def test_blank_scripts_and_embedded_mappings_are_not_verified(self):
        for mode in ["engine", "platform"]:
            self.assertIn("empty-script", self.codes("// blank", mode))
        for mode in ["engine", "mapping", "platform"]:
            self.assertIn("embedded-mapping-unsupported", self.codes("<%$上周%>", mode))

    def test_conditions_require_both_sides(self):
        for expr in ["if(=ok)", "null_if(flag= )", "if(flag)", "[ =ok]", "[field= ]"]:
            with self.subTest(expr=expr):
                self.assertEqual("fail", validator.check_mapping_expression(expr)["status"])
        for expr in ["if(flag=0)", "[field=ok]", "null_if(flag=Y)::int"]:
            self.assertEqual(set(), self.codes(expr, "mapping"))

    def test_placeholder_requires_target_evidence(self):
        self.assertIn("unverified-bostype", self.codes("#{new_boid(BOSTYPE)}", "mapping"))
        self.assertEqual(set(), self.codes("#{new_boid(ABCDEF01)}", "mapping"))

    def test_non_engine_compile_request_is_explicit_and_does_not_run(self):
        with patch.object(validator, "runtime_compile", side_effect=AssertionError("unexpected compile")):
            for mode, value, status in [("mapping", "count", "warn"), ("platform", "return 2;", "warn"),
                                        ("general", "return 2;", "warn"), ("mapping", "[0]", "fail")]:
                result = validator.check_script_with_runtime(value, mode, True)
                self.assertEqual(status, result["status"])
                self.assertIsNone(result["runtime"])
                self.assertIn("runtime-not-applicable", {f["code"] for f in result["findings"]})
                self.assertEqual(len(result["findings"]), result["finding_count"])


if __name__ == "__main__":
    unittest.main()
