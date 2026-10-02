"""Additive current worker/admission/control packaging. Create-new sources only."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def main():
    old_pose=HERE/'run_corrected_combined_exact_pose_14188_v11.py';assert sha(old_pose)=='7FF432FCBEEFD9D9CEA4EAE41E49E33B49704AB8FCCFA382E5A5926DEA6FFDBE'
    old_attach=HERE/'run_named_weapon_attachment_14188_v6.py';assert sha(old_attach)=='520538A6F352D1487296ED73734A16FA29B2320550615F21AAA2A81DAA6985B6'
    new_noimage='413FE065A145CC3914DCF0A842665ECB26FD81E71B6DEA40BCABFB3AB8268E29';assert sha(HERE/'run_corrected_combined_noimage_14188_v12.py')==new_noimage
    t=old_pose.read_text().replace('run_corrected_combined_noimage_14188_v11.py','run_corrected_combined_noimage_14188_v12.py').replace('binding_v11_api','binding_v12_api').replace('1BB2718F0B0CCB1179C86E64E2FAFA6D8DBBC9CFA80BE855845079AA201B2C27',new_noimage).replace('Frozen NoimageV11','Frozen NoimageV12').replace('corrected-combined-noimage-run.14188.v11','corrected-combined-noimage-run.14188.v12').replace('explicit V11 contract','explicit V12 contract').replace('Binding V11 source','Binding V12 source').replace('corrected-combined-context-pose-plan.14188.v11','corrected-combined-context-pose-plan.14188.v12').replace('corrected-combined-context-pose-run.14188.v11','corrected-combined-context-pose-run.14188.v12')
    extra=(HERE/'query_worker_admission_14188_v1.py').read_text()
    t=t.replace('def admit_binding(path,pin,candidate,candidate_sha):',extra+'\n\ndef admit_binding(path,pin,candidate,candidate_sha):')
    t=t.replace("    first=r.get('first_load_resume',{})","    admit_query_worker(path,r)\n    first=r.get('first_load_resume',{})")
    t=t.replace("    p['pins'][str(parent_v6)]=sha(parent_v6)","    p['pins'][str(parent_v6)]=sha(parent_v6)\n    p['pins'].update(admit_query_worker(binding,json.loads(Path(binding).read_text())))\n    parent_v11=HERE/'run_corrected_combined_exact_pose_14188_v11.py';require(sha(parent_v11)=='7FF432FCBEEFD9D9CEA4EAE41E49E33B49704AB8FCCFA382E5A5926DEA6FFDBE','Frozen PoseV11 changed');p['pins'][str(parent_v11)]=sha(parent_v11)")
    new_pose=HERE/'run_corrected_combined_exact_pose_14188_v12.py'
    with new_pose.open('x') as f:f.write(t)
    t=old_attach.read_text().replace('run_corrected_combined_exact_pose_14188_v11.py','run_corrected_combined_exact_pose_14188_v12.py').replace('7FF432FCBEEFD9D9CEA4EAE41E49E33B49704AB8FCCFA382E5A5926DEA6FFDBE',sha(new_pose)).replace('1BB2718F0B0CCB1179C86E64E2FAFA6D8DBBC9CFA80BE855845079AA201B2C27',new_noimage).replace('named-weapon-attachment-plan.14188.v6','named-weapon-attachment-plan.14188.v7').replace('named-weapon-attachment-run.14188.v6','named-weapon-attachment-run.14188.v7').replace('admit_current_control_capture_14188_v1.py','admit_current_control_capture_14188_v2.py')
    t=t.replace("    pose.verify_static();pose.admit_candidate(demo,pin);", "    require(sha(CONTROL)=='5DFB1C86491FE1771C0DFA1FFFC1DEE9E75F807C93A432E0775B2ED233BC1477','Frozen current control helper changed')\n    pose.verify_static();pose.admit_candidate(demo,pin);")
    t=t.replace("    pins[str(original)]=sha(original)","    pins[str(original)]=sha(original)\n    previous_v6=HERE/'run_named_weapon_attachment_14188_v6.py';require(sha(previous_v6)=='520538A6F352D1487296ED73734A16FA29B2320550615F21AAA2A81DAA6985B6','Frozen Attachment6 changed');pins[str(previous_v6)]=sha(previous_v6)")
    with (HERE/'run_named_weapon_attachment_14188_v7.py').open('x') as f:f.write(t)
    print('Pose12',sha(new_pose));print('Attachment7',sha(HERE/'run_named_weapon_attachment_14188_v7.py'))
if __name__=='__main__':main()
