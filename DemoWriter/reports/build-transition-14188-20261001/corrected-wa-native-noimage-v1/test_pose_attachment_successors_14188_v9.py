"""Production admission/flow with frozen fixtures; actual resident proof rejoin."""
import copy,importlib.util,json,sys,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
def load(file,name):
    s=importlib.util.spec_from_file_location(name,HERE/file);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
fpath=HERE/'test_pose_attachment_admission_14188_v8.py';src=fpath.read_text().replace('run_corrected_combined_exact_pose_14188_v8.py','run_corrected_combined_exact_pose_14188_v9.py').replace('corrected-combined-noimage-run.14188.v8','corrected-combined-noimage-run.14188.v9').replace('explicit V8 contract','explicit V9 contract').replace('corrected-combined-context-pose-run.14188.v8','corrected-combined-context-pose-run.14188.v9')
f=types.ModuleType('actual_pose9_admission');f.__file__=str(fpath);exec(compile(src,str(fpath),'exec'),f.__dict__)
f.f.f.pf.m=load('audit_native_presentation_14188_v2.py','pose9_auditor_actual')
class Admission(f.Added):
    def test_v8_receipt_cannot_masquerade(self):
        with self.assertRaises(ValueError):self.run_case(lambda r:r.update(schema='corrected-combined-noimage-run.14188.v8'))
    def test_capture_and_closure_execute_unchanged_except_receipt_schema(self):
        old=(HERE/'run_corrected_combined_exact_pose_14188_v6.py').read_text();new=(HERE/'run_corrected_combined_exact_pose_14188_v9.py').read_text();marker='def execute(path,pin):';self.assertEqual(old.split(marker,1)[1].replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v9'),new.split(marker,1)[1])
        old=(HERE/'run_named_weapon_attachment_14188_v1.py').read_text();new=(HERE/'run_named_weapon_attachment_14188_v3.py').read_text();self.assertEqual(old.split(marker,1)[1].replace('named-weapon-attachment-run.14188.v1','named-weapon-attachment-run.14188.v3'),new.split(marker,1)[1])
class ActualResident(unittest.TestCase):
    def test_repaired_A_actual_current_writer_whole_resident_proof(self):
        m=load('context_recipe_inputs_14188_v4.py','actual_recipe4');p=Path('C:/demoparser/DemoWriter/.scratch/current-A-active-slot-export-v3-cpu/context-recipe-inputs.json');r=json.loads(p.read_text());_,indexes,pins=m.admit(p,Path(r['candidate']),r['candidate_sha256']);self.assertEqual(set(indexes),{143,298});self.assertTrue(r['resident_active_slot_verified']);self.assertGreater(len(pins),30)
    def test_missing_resident_proof_or_stale_writer_refuses(self):
        m=load('context_recipe_inputs_14188_v4.py','actual_recipe4_negative');p=Path('C:/demoparser/DemoWriter/.scratch/current-A-active-slot-export-v3-cpu/context-recipe-inputs.json');r=json.loads(p.read_text());original=m.previous_v3.admit
        for change in ['missing','stale']:
            d=copy.deepcopy(r)
            if change=='missing':d.pop('resident_active_slot_verified')
            else:d['actors']['143']['candidate_source_graft']['active_slot_proof_sha256']='0'*64
            with patch.object(m.previous_v3,'admit',return_value=(d,{},{})),self.assertRaises(ValueError):m.admit(p,Path(r['candidate']),r['candidate_sha256'])
    def test_attachment_named_balkan_order_is_exact_and_old_manifest_preserved(self):
        m=load('audit_named_weapon_attachment_14188_v2.py','attachment3_asset_actual');rows=m.models();b=next(r for r in rows if 'tm_balkan' in r['model']);self.assertEqual(len(b['names']),86);self.assertEqual(b['names'].index('wpn'),24);self.assertTrue(b['no_model_remap'])
if __name__=='__main__':unittest.main(verbosity=2)
