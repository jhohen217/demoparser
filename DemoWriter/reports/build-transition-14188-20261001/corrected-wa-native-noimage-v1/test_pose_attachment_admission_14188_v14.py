"""Actual production admission with raw 24-snapshot fixtures; no native."""
import types,unittest,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
p=HERE/'test_pose_attachment_admission_14188_v12.py'
t=p.read_text().replace('run_corrected_combined_exact_pose_14188_v12.py','run_corrected_combined_exact_pose_14188_v14.py').replace('run_named_weapon_attachment_14188_v7.py','run_named_weapon_attachment_14188_v8.py').replace('build_pose_attachment_admission_14188_v12.py','build_pose_attachment_admission_14188_v14.py').replace('corrected-combined-noimage-run.14188.v12','corrected-combined-noimage-run.14188.v14').replace('corrected-combined-context-pose-run.14188.v12','corrected-combined-context-pose-run.14188.v14').replace('named-weapon-attachment-run.14188.v7','named-weapon-attachment-run.14188.v8').replace('explicit V12','explicit V14').replace("'adapter':'fast-owned-session-guard.14188.v2'","'adapter':'fast-owned-session-guard.14188.v3','outer_natural_exit_wrapper_preserved':True,'inner_original_guard_preserved':True,'original_guard_globals_resolved_from':'Session.assert_owned._v4_original_assert.__globals__'")
module=types.ModuleType('actual_fourteen_admission');module.__file__=str(p);exec(compile(t,str(p),'exec'),module.__dict__)
m=module.m
class Admission(module.Admission):
    def test_capture_execute_unchanged_except_schema_and_calibration_parent_preserved(self):
        for old,new,olds,news,initial,guarded in [
          ('run_corrected_combined_exact_pose_14188_v12.py','run_corrected_combined_exact_pose_14188_v14.py','corrected-combined-context-pose-run.14188.v12','corrected-combined-context-pose-run.14188.v14','        nc=helper.NetCon(sess);nc.connect()\n        simple.record_console_commands(nc,out,sess.assert_owned)\n        try:','        nc=helper.NetCon(sess)\n        try:\n            nc.connect()\n            simple.record_console_commands(nc,out,sess.assert_owned)'),
          ('run_named_weapon_attachment_14188_v7.py','run_named_weapon_attachment_14188_v8.py','named-weapon-attachment-run.14188.v7','named-weapon-attachment-run.14188.v8','        nc=helper.NetCon(sess);nc.connect();simple.record_console_commands(nc,out,sess.assert_owned)\n        try:','        nc=helper.NetCon(sess)\n        try:\n            nc.connect()\n            simple.record_console_commands(nc,out,sess.assert_owned)')]:
            a=(HERE/old).read_text().split('def execute(path,pin):')[1];b=(HERE/new).read_text().split('def execute(path,pin):')[1]
            self.assertEqual(a.replace(olds,news).replace(initial,guarded),b)
    def test_v3_outer_inner_or_globals_proof_refuses_missing_or_changed(self):
        for key,value in [('adapter','fast-owned-session-guard.14188.v2'),('outer_natural_exit_wrapper_preserved',False),('inner_original_guard_preserved',False),('original_guard_globals_resolved_from','Session.assert_owned.__globals__')]:
            with self.subTest(key=key),self.assertRaises(ValueError):self.run_case(lambda r:self.worker_change(r,'ownership-query-worker-installed.json',key,value))
    def test_v12_cannot_masquerade(self):
        with self.assertRaisesRegex(ValueError,'explicit V14'):self.run_case(lambda r:r.update(schema='corrected-combined-noimage-run.14188.v12'))
if __name__=='__main__':unittest.main(verbosity=2)
