"""Additive controlled launch-FPS observation; preserves frozen V1 diagnostic."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_backward_world_hud_diagnostic_14188_v1.py'
OUTPUT=HERE/'run_backward_world_hud_diagnostic_14188_v2.py'
def render():
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest().upper()=='A01C1686BB887DF34B78C7BC98F6EFEECAE794B9EAEE6B587625A19A17F258C6'
    s=PARENT.read_text().replace('owned-backward-world-hud-diagnostic-plan.14188.v1','owned-backward-world-hud-diagnostic-plan.14188.v2').replace('owned-backward-world-hud-diagnostic-run.14188.v1','owned-backward-world-hud-diagnostic-run.14188.v2')
    s=s.replace('def prepare(out,candidate,candidate_sha):\n','def prepare(out,candidate,candidate_sha):\n    require(sha(HERE/\'run_backward_world_hud_diagnostic_14188_v1.py\')==\'A01C1686BB887DF34B78C7BC98F6EFEECAE794B9EAEE6B587625A19A17F258C6\',\'Frozen V1 diagnostic lineage changed\')\n',1)
    s=s.replace("    return p\n\ndef collect_backward_schedule", "    p['pins'][str(HERE/'run_backward_world_hud_diagnostic_14188_v1.py')]='A01C1686BB887DF34B78C7BC98F6EFEECAE794B9EAEE6B587625A19A17F258C6'\n    p['launch_fps_max_requested']=256\n    p['launch_fps_setting_is_diagnostic_not_fix']=True\n    return p\n\ndef collect_backward_schedule",1)
    assert s.count("base+['launch','--fps-max','60']")==1
    s=s.replace("base+['launch','--fps-max','60']","base+['launch','--fps-max',str(plan['launch_fps_max_requested'])]",1)
    marker="            receipt['startup_pause']=pause_first_load(nc,helper,demo,sess,out)\n"
    replacement=marker+"            sess.assert_owned();fps_reply=nc.command(['fps_max'],timeout=8);sess.assert_owned()\n            receipt['controlled_launch_fps']={'launch_fps_max_requested':plan['launch_fps_max_requested'],'query_commands':['fps_max'],'raw_reply':fps_reply,'query_dispatches':1,'fix_claim':False}\n            write(out/'controlled-launch-fps-readback.json',receipt['controlled_launch_fps'])\n"
    assert s.count(marker)==1;s=s.replace(marker,replacement,1)
    return s
if __name__=='__main__':
    with OUTPUT.open('x',encoding='utf-8',newline='\n') as f:f.write(render())
    print(OUTPUT,hashlib.sha256(OUTPUT.read_bytes()).hexdigest().upper())
