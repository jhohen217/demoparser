"""Additive NoimageV8 admission; preserves every capture and closure operation."""
from pathlib import Path
import hashlib
HERE=Path(__file__).resolve().parent
NOIMAGE_SHA='307EE5C79FE6734293606944C6B9672B4DC0C21780AD281CE15489DC312AB0D4'
POSE_SHA='7A4D84B7F47A6AAD7DF1957AA42E51DE628DBD05E705A6636385FFA9D9ACAE6A'
ATTACH_SHA='5AF747AF869E9160C6950CE4CA4B947E7F131646D9E40F20745988D2662B8D28'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def transform_pose(source):
    s=source.replace('run_corrected_combined_noimage_14188_v6.py','run_corrected_combined_noimage_14188_v8.py').replace('binding_v6_api','binding_v8_api').replace('B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75',NOIMAGE_SHA).replace('corrected-combined-noimage-run.14188.v6','corrected-combined-noimage-run.14188.v8').replace('Frozen NoimageV6','Frozen NoimageV8').replace('explicit V6 contract','explicit V8 contract').replace('Binding V6 source','Binding V8 source').replace('corrected-combined-context-pose-plan.14188.v6','corrected-combined-context-pose-plan.14188.v8').replace('corrected-combined-context-pose-run.14188.v6','corrected-combined-context-pose-run.14188.v8').replace('context_recipe_inputs_14188_v3.py','context_recipe_inputs_14188_v4.py')
    marker="    require(r.get('closed') is True"
    check="    first=r.get('first_load_resume',{})\n    require(first.get('first_load_resume') is True and first.get('resume_dispatches')==1 and first.get('playdemo_dispatches')==0 and first.get('fresh_resume_marker_count')==1,'Binding lacks exact first-owned-load resume proof')\n    t=first.get('actual_initial_tick');require(type(t) is int and 0<=t<=600 and first.get('helper_claimed_paused_tick')==0 and first.get('startup_settle_seconds')==20 and first.get('startup_stable_reads')==3,'Binding startup admission differs')\n    require(first.get('stable_initial_cursor',{}).get('demo_tick_reads')==[t,t] and first.get('stable_cursor_after_fresh_ack',{}).get('demo_tick_reads')==[t,t],'Binding fresh startup cursor brackets differ')\n"
    assert s.count(marker)==1;s=s.replace(marker,check+marker)
    marker='    p=simple.prepare(out,candidate,pin);'
    lineage="    parent_v6=HERE/'run_corrected_combined_exact_pose_14188_v6.py';require(sha(parent_v6)=='"+POSE_SHA+"','Frozen PoseV6 source changed')\n"
    s=s.replace(marker,lineage+marker,1)
    s=s.replace("    p['pins'].update(recipe_pins)","    p['pins'][str(parent_v6)]=sha(parent_v6)\n    p['pins'].update(recipe_pins)",1)
    return s
def transform_attachment(source,pose_sha):
    s=source.replace('run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v8.py').replace(POSE_SHA,pose_sha).replace('B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75',NOIMAGE_SHA).replace('named-weapon-attachment-plan.14188.v1','named-weapon-attachment-plan.14188.v2').replace('named-weapon-attachment-run.14188.v1','named-weapon-attachment-run.14188.v2')
    marker='    pose.verify_static();'
    s=s.replace(marker,"    original=HERE/'run_named_weapon_attachment_14188_v1.py';require(sha(original)=='"+ATTACH_SHA+"','Frozen attachmentV1 changed')\n"+marker,1)
    s=s.replace("    pins.update(reader.build.verify_inputs())","    pins[str(original)]=sha(original)\n    pins.update(reader.build.verify_inputs())",1)
    return s
def main():
    old=HERE/'run_corrected_combined_exact_pose_14188_v6.py';assert sha(old)==POSE_SHA
    new=HERE/'run_corrected_combined_exact_pose_14188_v8.py'
    with new.open('x',encoding='utf-8') as f:f.write(transform_pose(old.read_text()))
    old=HERE/'run_named_weapon_attachment_14188_v1.py';assert sha(old)==ATTACH_SHA
    with (HERE/'run_named_weapon_attachment_14188_v2.py').open('x',encoding='utf-8') as f:f.write(transform_attachment(old.read_text(),sha(new)))
if __name__=='__main__':main()
