"""Predeclared six-case start/reverse/stop control, numeric only."""
import argparse
import collections
import json
from pathlib import Path
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..ground_body_values_2000947_v1 import update
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_live_server_ground_2000947_v2 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore
from .capture_live_server_orientation_2000947_v2 import RELEASE


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase ground control required')
    cases=[]
    for name,start,stop,stance,yaw in [('forward_back','forward','back',[],1280),('back_forward','back','forward',[],-1280),
        ('left_right','left','right',[],1280),('right_left','right','left',[],-1280),
        ('crouch_forward_back','forward','back',['+duck'],1280),('crouch_back_forward','back','forward',['+duck'],-1280)]:
        cases.append(dict(name=name,start=start,reverse=stop,stance=stance,yaw=yaw,view_yaw={'forward':0,'back':180,'left':-90,'right':90}[start]))
    path=Path(str(a.out)+'.plan.json')
    refs={k:io.pin(io.SCRATCH/file)for k,file in dict(profile='ground-body-profile-2000947-v1.json',stationary_profile='stationary-body-profile-2000947-v1.json',cosine_profile='tier0-cosf-profile-2000947-v1.json').items()}
    plan=dict(schema='live-server-ground-control.2000947.v2',producer=io.pin(__file__),reader=io.pin(Path(__file__).with_name('readonly_live_server_ground_2000947_v2.py')),
        primitive=io.pin(Path(update.__code__.co_filename)),**refs,cases=cases,duration=2.8,
        timeline=dict(stance=0.,start=.25,yaw_impulses=[.65,.8],reverse=1.15,release=1.8),
        parent_attempt='live-server-ground-control-2000947-v1',sampling='Yield between samples; drain NetCon every100ms to avoid a blocking receive on every observation.',runway='Rotate each initial view so all four local start directions travel east through the same known corridor. Paired source origins are recorded; numeric gates never use their measured errors.',
        policy=dict(minimum_eligible_per_case=30,minimum_start2_per_noncrouched_case=2,minimum_idle_to3_per_crouched_case=1,minimum_plant6_per_noncrouched_case=2,minimum_nontrivial_moving_per_case=3,
            comparison='All eligible f32 body/differences/rate and all state/direction/timers/flags bit exact. No target output supplies an input.',
            domain='Unchanged generations,consecutive observed ticks,current simulation tick equals sampled global tick,prior Aim copy equals current Aim,grounded currentMoveType1,cleared init,owner-world0,unpaused,fraction0.'),
        frames_saved=0,conversion_qualified=False)
    if path.exists():io.require(io.document(path)[1]==plan,'Exact sealed ground plan required')
    else:
        with path.open('x',encoding='utf8')as f:json.dump(plan,f,indent=2)
    ref=io.pin(path)
    if a.prepare_only:print(json.dumps(dict(plan=ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        io.require(observer.ground_ref==plan['profile']and observer.stationary_ref==plan['stationary_profile']and observer.cosine_ref==plan['cosine_profile'],'Exact ground control profiles required')
        report['live_server_ground']=dict(plan=ref,profile=observer.ground_ref,cosine_profile=observer.cosine_ref,cosine_module=observer.cosine_module,
            windows=[],fps_controls=[],settings_restored=False,updater_calls_observed=False,conversion_qualified=False);save()
    def run(observer,send,read,report,save):
        result=report['live_server_ground'];controls=result['fps_controls'];apply(send,read,120,controls);save()
        try:
            local=observer.local_player()
            for case in cases:
                send(*RELEASE,'yaw 0 1 1','slot1','setpos -1947 -965 -400',f"setang 0 {case['view_yaw']} 0");read(.8)
                w=dict(case=case['name'],rows=[],commands=[],refusals={});result['windows'].append(w);save()
                steps=[(0.,case['stance']),(.25,['+'+case['start']]),(.65,[f"yaw {case['yaw']} 1 1"]),(.8,[f"yaw {-case['yaw']} 1 1"]),
                    (1.15,['-'+case['start'],'+'+case['reverse']]),(1.8,list(RELEASE))]
                start=time.monotonic();at=0;last=None;refused=collections.Counter();next_drain=0.
                while True:
                    elapsed=time.monotonic()-start;io.require(elapsed<=3.3,'Bounded ground control phase required')
                    while at<len(steps)and steps[at][0]<=elapsed:
                        requested,commands=steps[at];send(*commands);w['commands'].append(dict(requested_seconds=requested,sent_elapsed_seconds=time.monotonic()-start,commands=commands));at+=1
                    if elapsed>=2.8:break
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'],row['state_hex'])
                        if key!=last:w['rows'].append(dict(elapsed_wall_seconds=time.monotonic()-start,**row));last=key
                    except(ValueError,OSError)as error:refused[str(error)]+=1
                    if elapsed>=next_drain:read(.001);next_drain=elapsed+.1
                    else:time.sleep(0)
                w['refusals']=dict(refused);save();io.require(at==len(steps)and len(w['rows'])>=30,'Every prescribed command and observed ground window required')
        finally:
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls);result['settings_restored']=all(v['restored']for v in controls);save()
        io.require(io.pin(path)==ref and all(io.pin(v['path'])==v for v in(plan['producer'],plan['reader'],plan['primitive'],*refs.values())),'Sealed ground inputs changed')
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
        control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
