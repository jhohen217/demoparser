"""Additive admission only. Capture, context, pose ABI and exported data unchanged."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
OLD='9C98DC3BC3D4547DAF4142773AEC457176A167F2E7BD44AED0AEC23452363DDF'
NEW='A79E8EE0A995F651B0A91FFEA8F105F74C0141EBC8C1244A1720C01C464D1BC5'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def main():
    prev=HERE/'run_corrected_combined_exact_pose_14188_v9.py';assert sha(prev)=='EBA551AB39DE6F142D21BC0CE2B179D3FF696B755EC70FD8AFFD1E1B9007A556'
    assert sha(HERE/'run_corrected_combined_noimage_14188_v10.py')==NEW
    t=prev.read_text().replace('run_corrected_combined_noimage_14188_v9.py','run_corrected_combined_noimage_14188_v10.py').replace('binding_v9_api','binding_v10_api').replace(OLD,NEW).replace('Frozen NoimageV9','Frozen NoimageV10').replace('corrected-combined-noimage-run.14188.v9','corrected-combined-noimage-run.14188.v10').replace('explicit V9 contract','explicit V10 contract').replace('Binding V9 source','Binding V10 source').replace('corrected-combined-context-pose-plan.14188.v9','corrected-combined-context-pose-plan.14188.v10').replace('corrected-combined-context-pose-run.14188.v9','corrected-combined-context-pose-run.14188.v10')
    t=t.replace("    t=first.get('actual_initial_tick');", "    step=first.get('startup_bounded_step',{})\n    require(first.get('startup_bounded_step_applied') is True and type(step.get('commands')) is list and len(step['commands'])==2 and step['commands'][0]=='demo_step_tick 1' and step['commands'][1]=='echo '+step.get('fresh_marker','') and step.get('bounded_step_dispatches')==1 and step.get('playdemo_dispatches')==0 and step.get('fresh_marker_count')==1,'Binding startup bounded step absent/repeated or wrong marker')\n    t=first.get('actual_initial_tick');")
    t=t.replace("and step['commands'][1]=='echo '+step.get('fresh_marker','') and step.get('bounded_step_dispatches')==1 and step.get('playdemo_dispatches')==0 and step.get('fresh_marker_count')==1", "and type(step.get('fresh_marker')) is str and step['fresh_marker'].startswith('NOIMAGE_STARTUP_STEP_') and len(step['fresh_marker'])==45 and all(x in '0123456789abcdef' for x in step['fresh_marker'][-24:]) and step['commands'][1]=='echo '+step['fresh_marker'] and type(step.get('bounded_step_dispatches')) is int and step['bounded_step_dispatches']==1 and type(step.get('playdemo_dispatches')) is int and step['playdemo_dispatches']==0 and type(step.get('fresh_marker_count')) is int and step['fresh_marker_count']==1")
    t=t.replace("    t=first.get('actual_initial_tick');", "    require(type(step.get('initial_reply')) is str and type(step.get('drain_reply')) is str and (step['initial_reply']+step['drain_reply']).count(step['fresh_marker'])==1,'Binding bounded-step raw acknowledgement absent or duplicated')\n    t=first.get('actual_initial_tick');")
    t=t.replace("    p['pins'][str(parent_v6)]=sha(parent_v6)","    p['pins'][str(parent_v6)]=sha(parent_v6)\n    parent_v9=HERE/'run_corrected_combined_exact_pose_14188_v9.py';require(sha(parent_v9)=='EBA551AB39DE6F142D21BC0CE2B179D3FF696B755EC70FD8AFFD1E1B9007A556','Frozen PoseV9 changed');p['pins'][str(parent_v9)]=sha(parent_v9)")
    new=HERE/'run_corrected_combined_exact_pose_14188_v10.py'
    with new.open('x') as f:f.write(t)
    prev_attach=HERE/'run_named_weapon_attachment_14188_v4.py';assert sha(prev_attach)=='FAA45955AAB35A2CDB96B66D9643D56CCCBDB7745EB06B38A50442A829685420'
    t=prev_attach.read_text().replace('run_corrected_combined_exact_pose_14188_v9.py','run_corrected_combined_exact_pose_14188_v10.py').replace('EBA551AB39DE6F142D21BC0CE2B179D3FF696B755EC70FD8AFFD1E1B9007A556',sha(new)).replace(OLD,NEW).replace('named-weapon-attachment-plan.14188.v4','named-weapon-attachment-plan.14188.v5').replace('named-weapon-attachment-run.14188.v4','named-weapon-attachment-run.14188.v5')
    t=t.replace("    pins[str(original)]=sha(original)","    pins[str(original)]=sha(original)\n    previous_calibration=HERE/'run_named_weapon_attachment_14188_v4.py';require(sha(previous_calibration)=='FAA45955AAB35A2CDB96B66D9643D56CCCBDB7745EB06B38A50442A829685420','Frozen Attachment4 changed');pins[str(previous_calibration)]=sha(previous_calibration)")
    with (HERE/'run_named_weapon_attachment_14188_v5.py').open('x') as f:f.write(t)
    print('Pose10',sha(new));print('Attachment5',sha(HERE/'run_named_weapon_attachment_14188_v5.py'))
if __name__=='__main__':main()
