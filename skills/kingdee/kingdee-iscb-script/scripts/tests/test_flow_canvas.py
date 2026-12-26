"""Read-only service-flow regressions with synthetic DTS data."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]


def export(nodes, links):
    return {"$entityname": "isc_service_flow", "number": "demo", "name": "巡检",
            "define_json_tag": {"nodes": nodes, "links": links}}


class FlowCanvasTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.data = export({
            "a": {"id": "a", "type": "ManualStarter", "title": "开始"},
            "b": {"id": "b", "type": "Script", "title": "归集非终点", "script": "return 'internal_value';"},
            "c": {"id": "c", "type": "End", "title": "结束"}},
            {"t1": {"source":"a","target":"b","title":"正常"},
             "t2": {"source":"b","target":"c","title":"保存","condition":"private_filter"},
             "t3": {"source":"b","target":"c","title":"忽略"},
             "t4": {"source":"b","target":"a","condition":"private_filter"}})
        self.source = self.write('base.dts', self.data)

    def write(self, name, value):
        record = dict(value, define_json_tag=json.dumps(value["define_json_tag"], ensure_ascii=False))
        path = self.home / name
        path.write_text('('+json.dumps(record, ensure_ascii=False)+')', encoding='utf-8')
        return path

    def run_cli(self, script, *args, status=0):
        cmd = [sys.executable,'-B',str(SCRIPTS / script),str(self.source),*args,'--flow','demo']
        result = subprocess.run(cmd, cwd=self.home, capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, status, result.stderr[:300])
        self.assertNotIn('internal_value',result.stdout)
        self.assertNotIn('private_filter',result.stdout)
        return result.stdout

    def test_arrows_preserve_parallel_routes_and_cycle_without_exposing_conditions(self):
        original = self.source.read_bytes()
        for fmt in ('html','mermaid'):
            text = self.run_cli('analyze_service_flow.py','--format',fmt)
            for v in ['保存','忽略','条件待核','归集非终点']:
                self.assertIn(v,text)
            if fmt=='html':
                self.assertEqual(text.count('class="wire"'),4)
                self.assertEqual(text.count('class="node '),3)
                self.assertEqual(text.count('data-from="n0_1" data-to="n0_2" data-label='),2)
        self.assertEqual(self.source.read_bytes(),original)

    def test_layout_allowlist_does_not_exempt_business_fields(self):
        trial = copy.deepcopy(self.data)
        scope = trial['define_json_tag']
        scope['links']['t2'].update(title="已保存",path="left|right")
        scope['nodes']['a']['coordinate'] = {'x':120,'y':80}
        def check(status):
            return json.loads(self.run_cli('check_flow_layout.py',self.write('trial.dts',trial),status=status))
        result = check(0)
        self.assertTrue(result['layoutChanged'])
        self.assertTrue(result['sameNonLayout'])
        for kind,key,k in [('nodes','b','script'),('nodes','b','title'),('links','t2','condition')]:
            with self.subTest(field=k):
                original = scope[kind][key][k]
                scope[kind][key][k] = "改动"
                self.assertFalse(check(1)['sameNonLayout'])
                scope[kind][key][k] = original
        scope['links']['t2']['target']='missing'
        self.run_cli('check_flow_layout.py',self.write('broken.dts',trial),status=2)

    def test_caption_moves_between_edges_count_as_a_layout_change(self):
        scope=self.data['define_json_tag']
        label=scope['links']['t3'].pop('title')
        scope['links']['t4']['title']=label
        result=json.loads(self.run_cli('check_flow_layout.py',self.write('moved.dts',self.data)))
        self.assertTrue(result['layoutChanged'])


if __name__ == '__main__':
    unittest.main()
