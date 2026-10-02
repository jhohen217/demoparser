from pathlib import Path
import hashlib
D=Path(__file__).resolve().parent
old=D/'run_corrected_combined_exact_pose_14188_v1.py';new=D/'run_corrected_combined_exact_pose_14188_v2.py';assert not new.exists()
s=old.read_text()
s=s.replace("run_corrected_combined_noimage_14188_v3.py','binding_v3_api'","run_corrected_combined_noimage_14188_v4.py','binding_v4_api'")
s=s.replace("require(r.get('closed') is True", "require(r.get('schema')=='corrected-combined-noimage-run.14188.v4','Binding receipt is not the reviewed V4 contract')\n    require(r.get('closed') is True",1)
s=s.replace("def join_readbacks(before,after):", "def admit_observer(r):\n    require(r.get('observer_target_is_census_target') is True and r['observer_camera']['local_current_pawn']['observer'].get('mode_u8')==3 and r['target']['HUD_match_measured'] is True,'Exact typed chase target/HUD changed')\n\ndef join_readbacks(before,after):\n    admit_observer(before);admit_observer(after)\n    require(before['observer_camera']==after['observer_camera'],'Typed observer changed during target batch')")
s=s.replace("        nc=helper.NetCon(sess);nc.connect()", "        nc=helper.NetCon(sess);nc.connect()\n        simple.record_console_commands(nc,out,sess.assert_owned)")
s=s.replace("            receipt['pre_injection_body']=read('pre-injection-body')", "            receipt['pre_injection_body']=read('pre-injection-body');admit_observer(receipt['pre_injection_body'])")
s=s.replace("                before=read('before-'+str(tick));require", "                before=read('before-'+str(tick));admit_observer(before);require")
s=s.replace('corrected-combined-exact-pose-plan.14188.v1','corrected-combined-exact-pose-plan.14188.v2').replace('corrected-combined-exact-pose-run.14188.v1','corrected-combined-exact-pose-run.14188.v2')
new.write_text(s)
for name in ['test_exact_pose_admission','test_exact_pose_flow']:
    p=D/(name+'_14188_v1.py');q=D/(name+'_14188_v2.py');assert not q.exists()
    t=p.read_text().replace('run_corrected_combined_exact_pose_14188_v1.py','run_corrected_combined_exact_pose_14188_v2.py').replace('test_noimage_flow_14188_v3.py','test_noimage_flow_14188_v4.py')
    if name=='test_exact_pose_admission':
        t=t.replace("return {'closed':True", "return {'schema':'corrected-combined-noimage-run.14188.v4','closed':True")
        t=t.replace("a={'comparison':", "a={'observer_target_is_census_target':True,'observer_camera':{'local_current_pawn':{'observer':{'mode_u8':3}}},'target':{'HUD_match_measured':True},'comparison':")
    q.write_text(t)
print(new,hashlib.sha256(new.read_bytes()).hexdigest().upper())
