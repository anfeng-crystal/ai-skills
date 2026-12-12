"""Saved response fixtures only. No tenant, credentials, network or imports."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ENTRY = Path(__file__).resolve().parents[1]/"scripts"/"inspect_api_catalog.py"


def page(n, rows, total=3, size=2):
    return {"status": True, "data": {"rows":rows, "pageNo":n, "pageSize":size, "totalCount":total}}


def row(number, method="GET"):
    return dict(number=number, name="private_sample", urlformat="/kapi/v2/demo",
                httpmethod_title=method, version_title="2.0", respentryentity=None,
                headerentryentity=[{"headervalue":"private_sample"}], errorcodeentity=[])


class CatalogTests(unittest.TestCase):
    def invoke(self, payload, *extra, code=0, include_number=True):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"catalog.json"
            content = payload if isinstance(payload, str) else json.dumps(payload)
            path.write_text(content, encoding="utf-8")
            number = ["--number", "A"] if include_number else []
            proc = subprocess.run([sys.executable, str(ENTRY), str(path), *number, *extra],
                                  capture_output=True, text=True)
            self.assertEqual(code, proc.returncode, proc.stderr)
            self.assertEqual(content, path.read_text(encoding="utf-8"))
            self.assertNotIn("private_sample", proc.stdout + proc.stderr)
            self.assertNotIn("/kapi/v2", proc.stdout)
            return json.loads(proc.stdout)

    def test_path_alone_identifies_an_export_without_numbers(self):
        item = row("A")
        del item["number"]
        data = page(1, [item], 1)
        self.assertEqual("unique", self.invoke(data, "--path", "/kapi/v2/demo", include_number=False)["result"])
        self.assertEqual("incomplete", self.invoke(data, "--path", "/kapi/v2/demo", code=1)["result"])
        self.assertEqual("invalid", self.invoke(data, "--method", "GET", include_number=False, code=2)["result"])

    def test_out_of_order_pages_and_exact_match(self):
        result = self.invoke([page(2, [row("A")]), page(1, [row("AB"),row("B")])])
        self.assertEqual(("unique",3,1), (result["result"], result["rowCount"], result["matchCount"]))
        chosen = result["matches"][0]
        self.assertEqual((2,1,1,None,0), tuple(chosen[k] for k in
            ("page","row","headerCount","responseCount","errorCount")))

    def test_duplicate_numbers_require_resolution(self):
        data = page(1,[row("A"),row("A", "POST")],2)
        self.assertEqual("ambiguous", self.invoke(data, code=1)["result"])
        result = self.invoke(data, "--method", "POST", "--version", "2.0", "--path", "/kapi/v2/demo")
        self.assertEqual(2,result["matches"][0]["row"])

    def test_missing_page_or_unknown_filter_field_is_incomplete(self):
        item=row("A")
        del item["httpmethod_title"]
        item["httpmethod"]="1"
        for data,args in [(page(1,[row("A"),row("B")]), []),
                          (page(1,[row("A")],2), []),
                          (page(1,[row("A"),item],2),["--method","GET"]),
                          ({"status":True,"data":{"rows":[row("A")]}},[])]:
            with self.subTest(args=args):
                self.assertEqual("incomplete", self.invoke(data,*args,code=1)["result"])

    def test_empty_or_no_exact_number(self):
        for data in [page(1,[],0),page(1,[row("AA")],1)]:
            self.assertEqual("not_found",self.invoke(data,code=1)["result"])

    def test_repeated_page_inconsistent_totals_and_malformed_responses(self):
        one = page(1,[row("A"),row("B")])
        bad = [[], [one,one], [one,page(2,[row("C")],4)], page(True,[],0), page(1,[],1,0),
               page(1,[row("A")],0),page(1,[None],1),page(1,[row("A")],True),
               {"status":False,"message":"private_sample","data":one["data"]},
               {"status":"true","data":one["data"]}]
        for i,data in enumerate(bad):
            with self.subTest(i=i):
                self.assertEqual("invalid",self.invoke(data,code=2)["result"])

    def test_catalog_bounds_retain_full_match_count(self):
        result=self.invoke(page(1,[row("A")]*101,101,101),code=1)
        self.assertEqual((101,100),(result["matchCount"],len(result["matches"])))


    def test_bad_status_code_method_disagreement_and_duplicate_keys(self):
        data = page(1, [row("A")], 1)
        for code in ["603", False, 0.0]:
            with self.subTest(code=code):
                self.assertEqual("invalid", self.invoke({**data, "errorCode":code}, code=2)["result"])
        for code in [0, "0"]:
            self.assertEqual("unique", self.invoke({**data, "errorCode":code})["result"])
        conflict = page(1,[{**row("A"), "httpmethod":"POST"}],1)
        self.assertEqual("invalid",self.invoke(conflict, "--method", "GET",code=2)["result"])
        self.assertEqual("invalid", self.invoke(conflict, "--method", "POST", code=2)["result"])
        self.assertEqual("unique",self.invoke(page(1,[{**row("A"), "httpmethod":"01"}],1))["result"])
        raw = json.dumps(data)
        for value in (raw.replace('"status": true','"status":false, "status":true'),
                      raw.replace('"number": "A"', '"number":"B", "number":"A"')):
            self.assertEqual("invalid",self.invoke(value,code=2)["result"])

    def test_typo_does_not_echo_argument(self):
        self.assertEqual("invalid",self.invoke(page(1,[],0),"--paths","private_sample",code=2)["result"])


if __name__ == "__main__":
    unittest.main()
