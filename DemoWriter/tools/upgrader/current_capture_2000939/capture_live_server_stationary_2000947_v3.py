"""Repeat stationary turns using the measured one-impulse yaw command."""
import argparse
import collections
import json
from pathlib import Path
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..stationary_body_values_2000947_v2 import update
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_live_server_stationary_2000947_v2 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore
from .capture_live_server_orientation_2000947_v2 import RELEASE


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase acquisition required')
    path=Path(str(a.out)+'.plan.json');cases=[]
    for kind,stance,rate,end,duration in [('fast_stand',[],6400.,1.2,3.5),('slow_stand',[],1280.,1.5,5.),('fast_crouch',['+duck'],6400.,1.2,3.5)]:
        for sign in(1,-1):cases.append(dict(name=kind+'_'+str(sign),stance=stance,yaw=sign*rate,turn_start=.5,turn_end=end,duration=duration))
    plan=dict(schema='live-server-stationary-control.2000947.v3',producer=io.pin(__file__),
        reader=io.pin(Path(__file__).with_name('readonly_live_server_stationary_2000947_v2.py')),
        primitive=io.pin(Path(update.__code__.co_filename)),profile=io.pin(io.SCRATCH/'stationary-body-profile-2000947-v1.json'),
        orientation_profile=io.pin(io.SCRATCH/'live-server-orientation-profile-2000947-v1.json'),
        recoil_profile=io.pin(io.SCRATCH/'live-server-recoil-profile-2000947-v1.json'),cases=cases,
        position=[-1947,-965,-400],view=[0,0,0],fixed_step=1/64,
        policy=dict(prediction='All prior stationary state plus prior scene yaw,current effective Aim/current speed,current clock and named weapon gameplay state. No observed target body/timer/state supplied as input.',
            accepted_prior_states=[1,4,5],minimum_eligible_per_case=20,minimum_turn5_per_fast_case=5,minimum_plant4_per_slow_case=5,
            comparison='Bit-exact f32 body,rate,outer differences,velocity and exact state/direction/timers/flags. Every eligible mismatch fails.',
            actual_domain='Consecutive observed global ticks,unchanged pawn/controller,grounded currentMoveType1,cleared initialization,unpaused owner-world0 and global fraction0; speed<=10.'),
        parent_attempt='live-server-stationary-control-2000947-v2',cosine_profile=io.pin(io.SCRATCH/'tier0-cosf-profile-2000947-v1.json'),input_policy='One yaw impulse,not held input. V1measured320->4.928degrees and20->0.308degrees; new requested magnitudes6400and1280are sealed before the run. Actual observed angles,not requested magnitudes,decide eligibility.',no_fire=True,frames_saved=0,conversion_qualified=False)
    if path.exists():io.require(io.document(path)[1]==plan,'Exact sealed stationary plan required')
    else:
        with path.open('x',encoding='utf8')as f:json.dump(plan,f,indent=2)
    ref=io.pin(path)
    if a.prepare_only:print(json.dumps(dict(plan=ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        io.require(observer.stationary_ref==plan['profile']and observer.server_recoil_ref==plan['recoil_profile']
            and observer.server_profile_ref==plan['orientation_profile'],'Exact stationary profiles required')
        io.require(observer.cosine_ref==plan['cosine_profile'],'Exact actual loaded cosine proof required')
        report['live_server_stationary']=dict(plan=ref,profile=observer.stationary_ref,cosine_profile=observer.cosine_ref,cosine_module=observer.cosine_module,windows=[],fps_controls=[],settings_restored=False,
            updater_calls_observed=False,conversion_qualified=False);save()
    def run(observer,send,read,report,save):
        result=report['live_server_stationary'];controls=result['fps_controls'];apply(send,read,120,controls);save()
        try:
            local=observer.local_player()
            for case in cases:
                send(*RELEASE,'yaw 0 1 1','slot1','setpos -1947 -965 -400','setang 0 0 0');read(.8)
                window=dict(case=case['name'],rows=[],commands=[],refusals={});result['windows'].append(window);save()
                steps=[(0.,case['stance']),(case['turn_start'],[f"yaw {case['yaw']:.6f} 1 1"]),
                    (case['turn_end'],['yaw 0 1 1']),(case['duration']-.2,list(RELEASE))]
                start=time.monotonic();at=0;last=None;refused=collections.Counter()
                while True:
                    elapsed=time.monotonic()-start;io.require(elapsed<=case['duration']+.5,'Bounded stationary phase required')
                    while at<len(steps)and steps[at][0]<=elapsed:
                        requested,commands=steps[at];send(*commands);window['commands'].append(dict(requested_seconds=requested,sent_elapsed_seconds=time.monotonic()-start,commands=commands));at+=1
                    if elapsed>=case['duration']:break
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'],row['state_hex'])
                        if key!=last:window['rows'].append(dict(elapsed_wall_seconds=time.monotonic()-start,**row));last=key
                    except(ValueError,OSError)as error:refused[str(error)]+=1
                    read(.002)
                window['refusals']=dict(refused);save()
                io.require(at==len(steps)and len(window['rows'])>=20,'All stationary commands and observations required')
        finally:
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls)
            result['settings_restored']=all(v['restored']for v in controls);save()
        io.require(io.pin(path)==ref and all(io.pin(v['path'])==v for v in(plan['producer'],plan['reader'],plan['primitive'],plan['profile'],plan['cosine_profile'])),
            'Sealed native stationary inputs changed')
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
        control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
