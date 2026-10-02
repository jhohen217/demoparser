"""Actual additive admission, frozen raw fixture with external effects mocked."""
import importlib.util,sys,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
fixture=HERE/'test_context_pose_admission_14188_v6.py'
source=fixture.read_text().replace('run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v8.py').replace('corrected-combined-noimage-run.14188.v6','corrected-combined-noimage-run.14188.v8').replace('explicit V6 contract','explicit V8 contract')
source=source.replace("r['presentation_verdict']=m.simple.presentation_verdict(r);return r,candidate", "r['first_load_resume']={'first_load_resume':True,'actual_initial_tick':6,'helper_claimed_paused_tick':0,'resume_dispatches':1,'playdemo_dispatches':0,'fresh_resume_marker_count':1,'startup_settle_seconds':20,'startup_stable_reads':3,'stable_initial_cursor':{'demo_tick_reads':[6,6]},'stable_cursor_after_fresh_ack':{'demo_tick_reads':[6,6]}};r['presentation_verdict']=m.simple.presentation_verdict(r);return r,candidate")
f=types.ModuleType('actual_pose8_admission_fixture');f.__file__=str(fixture);exec(compile(source,str(fixture),'exec'),f.__dict__)
class Added(f.Admission):
    def test_startup_missing_replay_mutation_or_bracket_mismatch_rejects(self):
        changes=[lambda r:r.pop('first_load_resume'),lambda r:r['first_load_resume'].update(playdemo_dispatches=1),lambda r:r['first_load_resume'].update(actual_initial_tick=601),lambda r:r['first_load_resume'].update(actual_initial_tick=False),lambda r:r['first_load_resume']['stable_cursor_after_fresh_ack'].update(demo_tick_reads=[6,7])]
        for change in changes:
            with self.assertRaises(ValueError):self.run_case(change)
    def test_v6_or_v7_cannot_masquerade_as_v8(self):
        for schema in ['corrected-combined-noimage-run.14188.v6','corrected-combined-noimage-run.14188.v7']:
            with self.assertRaises(ValueError):self.run_case(lambda r:r.update(schema=schema))
    def test_capture_and_closure_execute_unchanged_except_receipt_schema(self):
        old=(HERE/'run_corrected_combined_exact_pose_14188_v6.py').read_text();new=(HERE/'run_corrected_combined_exact_pose_14188_v8.py').read_text();marker='def execute(path,pin):'
        self.assertEqual(old.split(marker,1)[1].replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v8'),new.split(marker,1)[1])
        old=(HERE/'run_named_weapon_attachment_14188_v1.py').read_text();new=(HERE/'run_named_weapon_attachment_14188_v2.py').read_text();self.assertEqual(old.split(marker,1)[1].replace('named-weapon-attachment-run.14188.v1','named-weapon-attachment-run.14188.v2'),new.split(marker,1)[1])
if __name__=='__main__':unittest.main(verbosity=2)
