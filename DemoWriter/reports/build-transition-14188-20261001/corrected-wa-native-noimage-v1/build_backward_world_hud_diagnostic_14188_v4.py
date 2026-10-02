"""Create-only startup setup from successful current integer-step probe."""
import ast,hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE/'run_backward_world_hud_diagnostic_14188_v3.py'
PARENT_SHA='EC5D7B28142B382147BFB566C8D745DFEF70B53353905AE9CDBA0CD13C811E20'
OUTPUT=HERE/'run_backward_world_hud_diagnostic_14188_v4.py'
STARTUP='''def pause_first_load(nc,helper,demo,sess,out):
    sess.assert_owned();data=sess.data
    require(data.get('demo_path')==str(demo) and data.get('demo_sha256_pin','').upper()==sha(demo),'First loaded candidate path/hash differs')
    require(type(data.get('paused_after_load_demo_tick')) is int and data['paused_after_load_demo_tick']==0,'Helper did not admit fresh paused tick0')
    token=data.get('owner_token');require(isinstance(token,str) and token,'Fresh owner token absent')
    commands=['demo_timescale 1','demo_pause']
    reply=nc.command(commands,timeout=8);sess.assert_owned()
    write(out/'first-load-pause-setup.json',{'commands':commands,'dispatch_count':1,'reply':reply,'bounded_step_dispatches':0,'resume_dispatches':0,'playdemo_dispatches':0})
    settled=nc.stable_tick(3,20);sess.assert_owned()
    write(out/'first-load-startup-settled.json',{'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'observed_stable_tick':settled,'startup_settle_seconds':20,'startup_stable_reads':3,'allowed_initial_cursor_range':[0,600]})
    require(type(settled) is int and 0<=settled<=600,'Stable initial cursor outside existing full-play early range')
    text=nc.command(['demo_marktick'],timeout=8)
    write(out/'first-load-fresh-tick-ack.json',{'commands':['demo_marktick'],'reply':text,'observed_stable_tick':settled})
    sess.assert_owned();matches=re.findall(r"Marked tick\\s+(-?\\d+)\\s+in '([^'\\r\\n]+)'",text)
    require(len(matches)==1 and int(matches[0][0])==settled and Path(matches[0][1])==demo,'Fresh exact candidate settled-tick acknowledgement differs')
    row={'startup_setup':{'commands':commands,'reply':reply,'dispatch_count':1},'actual_initial_tick':settled,'startup_stable_reads':3,'startup_settle_seconds':20,'fresh_tick_ack':text,'helper_claimed_paused_tick':data['paused_after_load_demo_tick'],'bounded_step_dispatches':0,'resume_dispatches':0,'playdemo_dispatches':0,'measurement_exact_brackets_begin_at_anchor':7750}
    write(out/'startup-pause-acknowledgement.json',row)
    return row

'''
def render():
    assert hashlib.sha256(PARENT.read_bytes()).hexdigest().upper()==PARENT_SHA
    s=PARENT.read_text();tree=ast.parse(s);node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='pause_first_load')
    lines=s.splitlines(keepends=True);s=''.join(lines[:node.lineno-1])+STARTUP+''.join(lines[node.end_lineno:])
    s=s.replace('owned-backward-world-hud-diagnostic-plan.14188.v3','owned-backward-world-hud-diagnostic-plan.14188.v4').replace('owned-backward-world-hud-diagnostic-run.14188.v3','owned-backward-world-hud-diagnostic-run.14188.v4')
    s=s.replace('def prepare(out,candidate,candidate_sha):\n',f"def prepare(out,candidate,candidate_sha):\n    require(sha(HERE/'{PARENT.name}')=='{PARENT_SHA}','Frozen V3 lineage changed')\n",1)
    marker='    return p\n\ndef collect_backward_schedule';assert s.count(marker)==1
    s=s.replace(marker,f"    p['pins'][str(HERE/'{PARENT.name}')]='{PARENT_SHA}'\n    p['startup_setup_commands']=['demo_timescale 1','demo_pause']\n    p['startup_bounded_step_dispatches']=0\n"+marker,1)
    return s
if __name__=='__main__':
    with OUTPUT.open('x',encoding='utf-8',newline='\n') as f:f.write(render())
    print(OUTPUT,hashlib.sha256(OUTPUT.read_bytes()).hexdigest().upper())
