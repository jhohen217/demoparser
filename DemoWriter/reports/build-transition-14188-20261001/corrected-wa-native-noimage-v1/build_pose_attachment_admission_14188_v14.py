"""Create-new CPU drafts. Parent V14 must actually pass before preparation."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def once(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new)
def main():
    old_pose=HERE/'run_corrected_combined_exact_pose_14188_v12.py'
    old_attach=HERE/'run_named_weapon_attachment_14188_v7.py'
    assert sha(old_pose)=='DA5ED9C83B194D7C8D84920D32DE73E4D6B97EA39A3F9B0519074D93D8EDD3C9'
    assert sha(old_attach)=='5D09B06B17FE09EA309E633712D133E77AECF9A5E559528DC22818564E5E8516'
    noimage='04C357817386934595B192DD436E001D6560A79BCDDFC0885C34B0A348412841'
    assert sha(HERE/'run_corrected_combined_noimage_14188_v14.py')==noimage
    t=old_pose.read_text().replace('run_corrected_combined_noimage_14188_v12.py','run_corrected_combined_noimage_14188_v14.py').replace('binding_v12_api','binding_v14_api').replace('413FE065A145CC3914DCF0A842665ECB26FD81E71B6DEA40BCABFB3AB8268E29',noimage).replace('NoimageV12','NoimageV14').replace('Binding V12','Binding V14').replace('explicit V12','explicit V14').replace('corrected-combined-noimage-run.14188.v12','corrected-combined-noimage-run.14188.v14').replace('corrected-combined-context-pose-plan.14188.v12','corrected-combined-context-pose-plan.14188.v14').replace('corrected-combined-context-pose-run.14188.v12','corrected-combined-context-pose-run.14188.v14')
    t=once(t,"installed.get('adapter')=='fast-owned-session-guard.14188.v2'","installed.get('adapter')=='fast-owned-session-guard.14188.v3' and installed.get('outer_natural_exit_wrapper_preserved') is True and installed.get('inner_original_guard_preserved') is True and installed.get('original_guard_globals_resolved_from')=='Session.assert_owned._v4_original_assert.__globals__'")
    t=once(t,"        nc=helper.NetCon(sess);nc.connect()\n        simple.record_console_commands(nc,out,sess.assert_owned)\n        try:","        nc=helper.NetCon(sess)\n        try:\n            nc.connect()\n            simple.record_console_commands(nc,out,sess.assert_owned)")
    t=once(t,"    p['pins'][str(parent_v6)]=sha(parent_v6)","    p['pins'][str(parent_v6)]=sha(parent_v6)\n    parent_v12=HERE/'run_corrected_combined_exact_pose_14188_v12.py';require(sha(parent_v12)=='DA5ED9C83B194D7C8D84920D32DE73E4D6B97EA39A3F9B0519074D93D8EDD3C9','Frozen PoseV12 changed');p['pins'][str(parent_v12)]=sha(parent_v12)")
    new_pose=HERE/'run_corrected_combined_exact_pose_14188_v14.py'
    with new_pose.open('x') as f:f.write(t)
    t=old_attach.read_text().replace('run_corrected_combined_exact_pose_14188_v12.py',new_pose.name).replace('DA5ED9C83B194D7C8D84920D32DE73E4D6B97EA39A3F9B0519074D93D8EDD3C9',sha(new_pose)).replace('413FE065A145CC3914DCF0A842665ECB26FD81E71B6DEA40BCABFB3AB8268E29',noimage).replace('named-weapon-attachment-plan.14188.v7','named-weapon-attachment-plan.14188.v8').replace('named-weapon-attachment-run.14188.v7','named-weapon-attachment-run.14188.v8')
    t=once(t,"        nc=helper.NetCon(sess);nc.connect();simple.record_console_commands(nc,out,sess.assert_owned)\n        try:","        nc=helper.NetCon(sess)\n        try:\n            nc.connect()\n            simple.record_console_commands(nc,out,sess.assert_owned)")
    t=once(t,"    pins[str(original)]=sha(original)","    pins[str(original)]=sha(original)\n    previous_v7=HERE/'run_named_weapon_attachment_14188_v7.py';require(sha(previous_v7)=='5D09B06B17FE09EA309E633712D133E77AECF9A5E559528DC22818564E5E8516','Frozen Attachment7 changed');pins[str(previous_v7)]=sha(previous_v7)\n    if kind=='candidate':pins.update(parent.admit_query_worker(proof,json.loads(Path(proof).read_text())))")
    with (HERE/'run_named_weapon_attachment_14188_v8.py').open('x') as f:f.write(t)
    print('Pose14',sha(new_pose));print('Attachment8',sha(HERE/'run_named_weapon_attachment_14188_v8.py'))
if __name__=='__main__':main()
