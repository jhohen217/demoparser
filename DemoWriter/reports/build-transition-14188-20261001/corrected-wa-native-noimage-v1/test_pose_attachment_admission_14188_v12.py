"""Actual admission/raw production fixtures; worker evidence strict, no native."""
import types,unittest,json,importlib.util
from pathlib import Path
HERE=Path(__file__).resolve().parent;p=HERE/'test_pose_attachment_admission_14188_v11.py'
t=p.read_text().replace('run_corrected_combined_exact_pose_14188_v11.py','run_corrected_combined_exact_pose_14188_v12.py').replace('run_named_weapon_attachment_14188_v6.py','run_named_weapon_attachment_14188_v7.py').replace('build_pose_attachment_admission_14188_v11.py','build_pose_attachment_admission_14188_v12.py').replace('corrected-combined-noimage-run.14188.v11','corrected-combined-noimage-run.14188.v12').replace('corrected-combined-context-pose-run.14188.v11','corrected-combined-context-pose-run.14188.v12').replace('named-weapon-attachment-run.14188.v6','named-weapon-attachment-run.14188.v7').replace('explicit V11','explicit V12')
t=t.replace("old=(HERE/'run_corrected_combined_exact_pose_14188_v10.py')","old=(HERE/'run_corrected_combined_exact_pose_14188_v11.py')").replace(".replace('corrected-combined-context-pose-run.14188.v10'",".replace('corrected-combined-context-pose-run.14188.v11'")
t=t.replace("old=(HERE/'run_named_weapon_attachment_14188_v5.py')","old=(HERE/'run_named_weapon_attachment_14188_v6.py')").replace(".replace('named-weapon-attachment-run.14188.v5'",".replace('named-weapon-attachment-run.14188.v6'")
module=types.ModuleType('actual_twelve_admission');module.__file__=str(p);exec(compile(t,str(p),'exec'),module.__dict__)
m=module.module.fixture.m
class Admission(module.Admission):
    def test_capture_execute_unchanged_except_schema_and_calibration_parent_preserved(self):
        marker='def execute(path,pin):'
        old=(HERE/'run_corrected_combined_exact_pose_14188_v11.py').read_text();new=(HERE/'run_corrected_combined_exact_pose_14188_v12.py').read_text();self.assertEqual(old.split(marker)[1].replace('corrected-combined-context-pose-run.14188.v11','corrected-combined-context-pose-run.14188.v12'),new.split(marker)[1])
        old=(HERE/'run_named_weapon_attachment_14188_v6.py').read_text();new=(HERE/'run_named_weapon_attachment_14188_v7.py').read_text();self.assertEqual(old.split(marker)[1].replace('named-weapon-attachment-run.14188.v6','named-weapon-attachment-run.14188.v7'),new.split(marker)[1])
    def binding(self,tmp):
        r,c=super().binding(tmp);s=m.simple
        r['pins'].update({str(s.FAST_GUARD):s.FAST_GUARD_SHA,str(s.WORKER_EXE):m.sha(s.WORKER_EXE)})
        installed={'adapter':'fast-owned-session-guard.14188.v2','session_assert_owned_body_replaced':False,'one_fixed_cim_query_only':True,'owner_checks_weakened':False,'powershell5_worker_path':str(s.WORKER_EXE.resolve()),'worker_executable_sha256':m.sha(s.WORKER_EXE),'adapter_sha256':s.FAST_GUARD_SHA,'powershell_worker_pid':123}
        closed={'backend_identity_verified':True,'inherited_queries_restored':True,'session_guard_method_unchanged':True,'pid':123,'exit_code':0,'normal_stdin_eof':True,'socket_close_error':None}
        m.write(tmp/'ownership-query-worker-installed.json',installed);m.write(tmp/'ownership-query-worker-exit.json',closed);return r,c
    def worker_change(self,r,file,key,value):
        p=Path(r['snapshots'][0]['path']).parent/file;j=json.loads(p.read_text());j[key]=value;p.write_text(json.dumps(j))
    def test_worker_missing_failed_unrestored_wrong_identity_or_weakened_refuses(self):
        for file,key,value in [('ownership-query-worker-installed.json','session_assert_owned_body_replaced',True),('ownership-query-worker-installed.json','owner_checks_weakened',True),('ownership-query-worker-installed.json','one_fixed_cim_query_only',False),('ownership-query-worker-installed.json','adapter_sha256','0'*64),('ownership-query-worker-exit.json','pid',124),('ownership-query-worker-exit.json','exit_code',1),('ownership-query-worker-exit.json','normal_stdin_eof',False),('ownership-query-worker-exit.json','inherited_queries_restored',False),('ownership-query-worker-exit.json','backend_identity_verified',False),('ownership-query-worker-exit.json','socket_close_error',{'message':'socket failed'})]:
            with self.subTest(key=key),self.assertRaises(ValueError):self.run_case(lambda r:self.worker_change(r,file,key,value))
        with self.assertRaises(ValueError):self.run_case(lambda r:(Path(r['snapshots'][0]['path']).parent/'ownership-query-worker-exit.json').unlink())
    def test_v11_cannot_masquerade(self):
        with self.assertRaisesRegex(ValueError,'explicit V12'):self.run_case(lambda r:r.update(schema='corrected-combined-noimage-run.14188.v11'))
    def test_three_actual_closed_controls_admitted_by_attachment7(self):
        p=HERE/'run_named_weapon_attachment_14188_v7.py';spec=importlib.util.spec_from_file_location('actual_attachment7_control',p);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
        for folder,file in [('c4-current-control-v1','closed-current-b-c4-proof.json'),('push-current-control-v2','closed-current-control-proof.json'),('ursus-current-control-v2','closed-current-control-proof.json')]:
            p=HERE/folder/file;q=json.loads(p.read_text());self.assertEqual(a.control_admission.admit(p,a.sha(p),Path(q['demo']['path']),q['demo']['sha256']),q)
if __name__=='__main__':unittest.main(verbosity=2)
