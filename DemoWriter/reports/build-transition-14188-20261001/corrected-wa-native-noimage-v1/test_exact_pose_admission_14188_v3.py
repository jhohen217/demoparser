"""Actual V3 raw binding rejoin; no process/native effects."""
import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
D=Path(__file__).resolve().parent
def mod(name,file):
    s=importlib.util.spec_from_file_location(name,D/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=mod('pose_admit_v3','run_corrected_combined_exact_pose_14188_v3.py');f=mod('v5_raw_fixture','test_noimage_flow_14188_v5.py')
oldflow=mod('pose_v2_flow_tests','test_exact_pose_flow_14188_v2.py');oldflow.m=m
class PreservedFlow(oldflow.Tests):pass
class Admission(unittest.TestCase):
    def binding(self,tmp):
        candidate=tmp/'final.dem';candidate.write_bytes(b'CPU only');r={'schema':'corrected-combined-noimage-run.14188.v5','closed':True,'post_host_clear':True,'owned_exit_code':0,'full_playback':{'pass':True},'pins':{str(candidate):m.sha(candidate),str(Path(m.simple.__file__)):m.sha(m.simple.__file__)},'snapshots':[],'extra_wf2_snapshots':[],'checkpoints':[{'readbacks':[t,t]} for t in [600,2000,5200,3900,7750]]}
        schedule=[(t,298 if t not in (1315,1316,1317) else 143,'snapshots') for t in [145,146,1315,1316,1317,1549,1548,1549,1550]]+[(t,95,'extra_wf2_snapshots') for t in m.simple.WF2_TICKS]+[(1549,381,'knife')]
        for n,(t,target,key) in enumerate(schedule):
            expected=json.loads(json.dumps(m.simple.expected_at(t)));raw=f.native_fixture(expected,target);path=tmp/('raw-'+str(n)+'.json');m.write(path,raw);checks=m.simple.numeric_checks(raw,expected);checks['presentation_prerequisites']=f.pf.m.audit(raw);row={'tick':t,'target':target,'path':str(path),'sha256':m.sha(path),'checks':checks}
            if key=='knife':r['selected_knife_snapshot']=row
            else:r[key].append(row)
        r['presentation_verdict']=m.simple.presentation_verdict(r);return r,candidate
    def run_case(self,change=None):
        with tempfile.TemporaryDirectory(prefix='pose-v3-admit-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            tmp=Path(tmp);r,c=self.binding(tmp)
            if change:change(r)
            path=tmp/'binding.json';m.write(path,r);return m.admit_binding(path,m.sha(path),c,m.sha(c))
    def test_actual_explicit_V5_16raw_closedbinding_reproduced(self):
        r=self.run_case();self.assertEqual(r['presentation_verdict']['snapshot_count'],16)
    def test_missing_WF2_knife_or_base_refuses(self):
        for key in ('extra_wf2_snapshots','snapshots','selected_knife_snapshot'):
            def change(r):
                if key=='selected_knife_snapshot':r.pop(key)
                else:r[key].pop()
            with self.subTest(key=key),self.assertRaises(ValueError):self.run_case(change)
    def test_frozen_V4_schema_cannot_masquerade_as_V5(self):
        with self.assertRaisesRegex(ValueError,'explicit V5 contract'):self.run_case(lambda r:r.update(schema='corrected-combined-noimage-run.14188.v4'))
    def test_failure_normalexit_sourcepin_and_CPUverdict_refusals(self):
        changes=[lambda r:r.update(failure={'message':'retained'}),lambda r:r.update(owned_exit_code=1),lambda r:r['pins'].update({str(Path(m.simple.__file__)):'0'*64}),lambda r:r['presentation_verdict'].update(**{'pass':False})]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):self.run_case(change)
    def test_changed_raw_file_refuses_even_receipt_claims_success(self):
        def change(r):Path(r['snapshots'][0]['path']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'raw input changed'):self.run_case(change)
    def test_updated_raw_hash_does_not_bypass_actual_reaudit(self):
        def change(r):
            row=r['selected_knife_snapshot'];p=Path(row['path']);raw=json.loads(p.read_text());raw['target']['pawn_full_handle']+=32768;p.write_text(json.dumps(raw));row['sha256']=m.sha(p)
        with self.assertRaises(ValueError):self.run_case(change)
if __name__=='__main__':unittest.main(verbosity=2)
