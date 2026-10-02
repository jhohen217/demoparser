"""Reuse actual V6 OS fixtures with V7 production module and first-load shape."""
import importlib.util,sys,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
fixture=HERE/'test_noimage_flow_14188_v6.py'
source=fixture.read_text().replace("m=module('flow_v6','run_corrected_combined_noimage_14188_v6.py')","m=module('flow_v7','run_corrected_combined_noimage_14188_v7.py')")
source=source.replace("net=old.Net();events=[]","net=FirstLoadNet(demo);events=[]")
source=source.replace("'owner_token':'fixture'}","'owner_token':'fixture','demo_path':str(demo),'demo_sha256_pin':real_sha(demo),'paused_after_load_demo_tick':0}")
source=source.replace("return json.loads((out/'validation-receipt.json').read_text()),events,failure","events.append(('net',net.events,net.playdemo_after_eof));return json.loads((out/'validation-receipt.json').read_text()),events,failure")
injection='''class FirstLoadNet(old.Net):
    def __init__(self,demo):super().__init__();self.demo=demo;self.resumed=False;self.playdemo_after_eof=[]
    def command(self,c,timeout):
        if not self.resumed and c==['demo_marktick']:
            self.events.append(c);return "Marked tick 0 in '"+str(self.demo)+"'\\r\\n"
        if 'demo_resume' in c:
            if self.resumed:raise AssertionError('duplicate first resume')
            self.events.append(c);self.resumed=True;return c[-1][5:]+'\\r\\n'
        if c[0].startswith('playdemo'):self.playdemo_after_eof.append(self.finished)
        return super().command(c,timeout)
'''
source=source.replace('class Flow(unittest.TestCase):',injection+'class Flow(unittest.TestCase):',1)
f=types.ModuleType('actual_v7_fullflow_fixture');f.__file__=str(fixture);exec(compile(source,str(fixture),'exec'),f.__dict__)
class Tests(unittest.TestCase):
    def test_actual_production_fullflow_resumes_first_load_then_only_playdemo_after_eof(self):
        r,e,ex=f.Flow().run_flow();self.assertIsNone(ex,repr(ex));self.assertEqual(r['schema'],'corrected-combined-noimage-run.14188.v7');self.assertTrue(r['full_playback']['pass']);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(r['owned_exit_code'],0);self.assertTrue(r['presentation_verdict']['pass']);self.assertEqual(r['presentation_verdict']['snapshot_count'],24);self.assertEqual(len(r['checkpoints']),5)
        commands,qualified=e[-1][1:];plays=[c for c in commands if c[0].startswith('playdemo')];self.assertEqual(len(plays),1);self.assertEqual(qualified,[True]);resume=[c for c in commands if 'demo_resume' in c];self.assertEqual(len(resume),1);self.assertLess(commands.index(resume[0]),commands.index(plays[0]));self.assertEqual(r['first_load_resume']['playdemo_dispatches'],0)
        self.assertEqual([x['tick'] for x in r['snapshots']],[145,146,1315,1316,1317,1549,1548,1549,1550]);self.assertEqual([x['tick'] for x in r['extra_he_snapshots']],f.m.HE_TICKS);self.assertEqual([x['tick'] for x in r['extra_wf2_snapshots']],f.m.WF2_TICKS);self.assertEqual(r['selected_knife_snapshot']['target'],381)
if __name__=='__main__':unittest.main(verbosity=2)
