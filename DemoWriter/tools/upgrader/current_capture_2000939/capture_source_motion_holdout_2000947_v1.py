"""Fresh ground controls withheld from the fixed source-motion estimator."""
import argparse
import collections
import json
import math
from pathlib import Path
import re
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..ground_body_values_2000947_v1 import update
from ..source_motion_estimate_v1 import estimate
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_actual_move_type_2000947_v1 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore
from .owned_frame_time_2000943_v1 import exchange
from .capture_live_server_orientation_2000947_v2 import RELEASE


def cases():
    return [
        dict(name='diagonal_reverse',view_yaw=-45.,stance=[],start=['+forward','+left'],reverse=['-forward','-left','+back','+right'],duration=3.4),
        dict(name='walk_reverse',view_yaw=0.,stance=['+sprint'],start=['+forward'],reverse=['-forward','+back'],duration=3.4),
        dict(name='crouch_diagonal_reverse',view_yaw=45.,stance=['+duck'],start=['+forward','+right'],reverse=['-forward','-right','+back','+left'],duration=3.4),
        dict(name='turn_then_start',view_yaw=98.56,stance=[],start=['+forward'],reverse=[],duration=4.5),
        dict(name='yaw_wrap',view_yaw=175.,stance=[],start=['+back'],reverse=['-back','+forward'],duration=3.4),
    ]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase source-motion holdout required')
    path=Path(str(a.out)+'.plan.json')
    plan=dict(schema='source-motion-holdout.2000947.v1',producer=io.pin(__file__),reader=io.pin(Path(__file__).with_name('readonly_actual_move_type_2000947_v1.py')),
        primitive=io.pin(Path(update.__code__.co_filename)),estimator=io.pin(Path(estimate.__code__.co_filename)),cases=cases(),
        estimator_parameters=dict(friction=5.2,stop_speed=80.,intent_deadzone=128.,maximum=215.),
        policy=dict(minimum_observations_per_case=150,body_yaw_p95_degrees=.25,body_yaw_max_degrees=1.,minimum_state_share=.90,minimum_intent_compass_share=.95),
        interpretation='Source-derived estimate,not recovered usercmd. One native initial-state seed per case; all later controller inputs come from complete recorded motion except declared idle weapon/maximum. These numerical gates do not replace frozen native-bone/seam gates.',
        frames_saved=0,conversion_qualified=False)
    if path.exists():io.require(io.document(path)[1]==plan,'Exact sealed holdout plan required')
    else:
        with path.open('x',encoding='utf8')as stream:json.dump(plan,stream,indent=2)
    ref=io.pin(path)
    if a.prepare_only:print(json.dumps(dict(plan=ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        physics={}
        for name,expected in [('sv_friction',5.2),('sv_stopspeed',80.)]:
            reply=exchange(send,read,[name]);values=re.findall(r'(?m)^\s*'+name+r'\s*=\s*([-+]?\d+(?:\.\d+)?)\s*$',reply)
            io.require(len(values)==1 and math.isclose(float(values[0]),expected,rel_tol=0,abs_tol=.00001),'Actual physics setting differs: '+name)
            physics[name]=dict(value=float(values[0]),reply=reply[-4096:])
        report['live_server_ground']=dict(plan=ref,windows=[],fps_controls=[],settings_restored=False,physics_readbacks=physics,conversion_qualified=False);save()
    def run(observer,send,read,report,save):
        result=report['live_server_ground'];controls=result['fps_controls'];apply(send,read,120,controls);save()
        try:
            local=observer.local_player()
            for case in plan['cases']:
                send(*RELEASE,'yaw 0 1 1','slot1','setpos -1947 -965 -400',f"setang 0 {case['view_yaw']} 0");read(.8)
                window=dict(case=case['name'],rows=[],commands=[],refusals={});result['windows'].append(window);save()
                if case['name']=='turn_then_start':
                    steps=[(.25,['yaw 6400 1 1']),(.7,case['start']),(1.4,list(RELEASE)),(2.3,['yaw -6400 1 1'])]
                else:
                    steps=[(0.,case['stance']),(.25,case['start']),(.65,['yaw 1280 1 1']),(.8,['yaw -1280 1 1']),
                        (1.15,case['reverse']),(1.8,list(RELEASE))]
                start=time.monotonic();at=0;next_drain=0.;last=None;refused=collections.Counter()
                while True:
                    elapsed=time.monotonic()-start;io.require(elapsed<case['duration']+.5,'Bounded holdout phase required')
                    while at<len(steps)and steps[at][0]<=elapsed:
                        requested,commands=steps[at];send(*commands);window['commands'].append(dict(requested_seconds=requested,sent_elapsed_seconds=time.monotonic()-start,commands=commands));at+=1
                    if elapsed>=case['duration']:break
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'])
                        if key!=last:window['rows'].append(dict(elapsed_wall_seconds=time.monotonic()-start,**row));last=key
                    except(ValueError,OSError)as error:refused[str(error)]+=1
                    if elapsed>=next_drain:read(.001);next_drain=elapsed+.1
                    else:time.sleep(0)
                window['refusals']=dict(refused);save();io.require(at==len(steps)and len(window['rows'])>=150,'Declared commands and observation floor required')
        finally:
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls);result['settings_restored']=all(v['restored']for v in controls);save()
        io.require(io.pin(path)==ref and all(io.pin(v['path'])==v for v in(plan['producer'],plan['reader'],plan['primitive'],plan['estimator'])),'Holdout inputs changed')
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
        control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
