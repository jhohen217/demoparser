"""Actual V10 admission with inherited raw 24-sample fixtures. No native."""
import importlib.util,json,types,unittest,io,contextlib
from unittest.mock import patch
from pathlib import Path
HERE=Path(__file__).resolve().parent;p=HERE/'test_context_pose_admission_14188_v6.py'
t=p.read_text().replace('run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v10.py').replace('corrected-combined-noimage-run.14188.v6','corrected-combined-noimage-run.14188.v10').replace('explicit V6 contract','explicit V10 contract')
needle="r['presentation_verdict']=m.simple.presentation_verdict(r);return r,candidate"
assert t.count(needle)==1
t=t.replace(needle,"r['first_load_resume']={'first_load_resume':True,'actual_initial_tick':6,'helper_claimed_paused_tick':0,'resume_dispatches':1,'playdemo_dispatches':0,'fresh_resume_marker_count':1,'startup_settle_seconds':20,'startup_stable_reads':3,'stable_initial_cursor':{'demo_tick_reads':[6,6]},'stable_cursor_after_fresh_ack':{'demo_tick_reads':[6,6]},'startup_bounded_step_applied':True,'startup_bounded_step':{'commands':['demo_step_tick 1','echo NOIMAGE_STARTUP_STEP_'+('a'*24)],'fresh_marker':'NOIMAGE_STARTUP_STEP_'+('a'*24),'initial_reply':'NOIMAGE_STARTUP_STEP_'+('a'*24)+'\\n','drain_reply':'','bounded_step_dispatches':1,'playdemo_dispatches':0,'fresh_marker_count':1}};"+needle)
fixture=types.ModuleType('pose_ten_raw_fixture');fixture.__file__=str(p);exec(compile(t,str(p),'exec'),fixture.__dict__)
s=importlib.util.spec_from_file_location('pose_ten_fixture_auditor',HERE/'audit_native_presentation_14188_v2.py');aud=importlib.util.module_from_spec(s);s.loader.exec_module(aud);fixture.f.pf.m=aud
class Admission(fixture.Admission):
    def test_startup_step_missing_duplicate_wrongcommand_or_marker_refused(self):
        changes=[lambda r:r['first_load_resume'].pop('startup_bounded_step_applied'),lambda r:r['first_load_resume'].pop('startup_bounded_step'),lambda r:r['first_load_resume']['startup_bounded_step'].update(bounded_step_dispatches=2),lambda r:r['first_load_resume']['startup_bounded_step'].update(bounded_step_dispatches=True),lambda r:r['first_load_resume']['startup_bounded_step'].update(playdemo_dispatches=1),lambda r:r['first_load_resume']['startup_bounded_step'].update(fresh_marker_count=0),lambda r:r['first_load_resume']['startup_bounded_step'].update(initial_reply=''),lambda r:r['first_load_resume']['startup_bounded_step'].update(drain_reply='NOIMAGE_STARTUP_STEP_'+('a'*24)),lambda r:r['first_load_resume']['startup_bounded_step'].update(commands=['demo_step_tick 2','echo UNIQUE']),lambda r:r['first_load_resume']['startup_bounded_step'].update(commands=['demo_step_tick 1','echo OLD'])]
        for change in changes:
            with self.subTest(change=change),self.assertRaises(ValueError):self.run_case(change)
    def test_old_v9_receipt_cannot_masquerade(self):
        with self.assertRaisesRegex(ValueError,'explicit V10'):self.run_case(lambda r:r.update(schema='corrected-combined-noimage-run.14188.v9'))
    def test_startup_cursor_range_type_bracket_and_resume_proof_preserved(self):
        changes=[lambda r:r['first_load_resume'].update(actual_initial_tick=601),lambda r:r['first_load_resume'].update(actual_initial_tick=True),lambda r:r['first_load_resume'].update(resume_dispatches=2),lambda r:r['first_load_resume']['stable_cursor_after_fresh_ack'].update(demo_tick_reads=[6,7])]
        for change in changes:
            with self.assertRaises(ValueError):self.run_case(change)
    def test_capture_execute_unchanged_except_schema_and_calibration_parent_preserved(self):
        marker='def execute(path,pin):';old=(HERE/'run_corrected_combined_exact_pose_14188_v9.py').read_text();new=(HERE/'run_corrected_combined_exact_pose_14188_v10.py').read_text();self.assertEqual(old.split(marker)[1].replace('corrected-combined-context-pose-run.14188.v9','corrected-combined-context-pose-run.14188.v10'),new.split(marker)[1])
        old=(HERE/'run_named_weapon_attachment_14188_v4.py').read_text();new=(HERE/'run_named_weapon_attachment_14188_v5.py').read_text();self.assertEqual(old.split(marker)[1].replace('named-weapon-attachment-run.14188.v4','named-weapon-attachment-run.14188.v5'),new.split(marker)[1])
    def test_same_actual_final_export4_admitted_without_relabel_or_reexport(self):
        p=Path('C:/demoparser/DemoWriter/.scratch/final-14188-recipe-export-v4-root/context-recipe-inputs.json');r=json.loads(p.read_text());actual,indices,pins=fixture.m.recipes.admit(p,Path(r['candidate']),r['candidate_sha256']);self.assertEqual(actual,r);self.assertEqual(set(indices),{143,298});self.assertTrue(actual['resident_active_slot_verified']);self.assertEqual(r['candidate_sha256'],'8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893')
    def test_generator_reproduces_actual_source_text_without_writes(self):
        p=HERE/'build_pose_attachment_admission_14188_v10.py';s=importlib.util.spec_from_file_location('ten_builder_cpu',p);b=importlib.util.module_from_spec(s);s.loader.exec_module(b);original=Path.open;sinks={}
        class Sink(io.StringIO):
            def __exit__(self,*args):return False
        def opened(p,mode='r',*args,**kwargs):
            if mode=='x':sinks[p]=Sink();return sinks[p]
            return original(p,mode,*args,**kwargs)
        with patch.object(Path,'open',opened),contextlib.redirect_stdout(io.StringIO()):b.main()
        self.assertEqual(len(sinks),2)
        for p,sink in sinks.items():self.assertEqual(sink.getvalue(),p.read_text())
if __name__=='__main__':unittest.main(verbosity=2)
