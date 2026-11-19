"""Independent firing repeat for the declared prior-tick base-input policy."""
import argparse
import collections
import json
from pathlib import Path
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_live_server_recoil_2000947_v1 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore

RELEASE=('-forward','-back','-left','-right','-duck','-sprint','-attack','-attack2','-reload','-turnleft','-turnright','-jump')

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--prepare-only',action='store_true');a=parser.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase acquisition required')
    plan_path=Path(str(a.out)+'.plan.json');io.ordinary_path(plan_path.parent,(io.SCRATCH,))
    cases=[dict(name=mode+'_'+str(sign),movement=commands,view=[5,20*sign,0])for mode,commands in(
        ('standing',[]),('moving',['+forward']),('crouched',['+duck']))for sign in(1,-1)]
    model=Path(__file__).parents[1]/'live_server_recoil_values_2000947_v2.py'
    plan=dict(schema='live-server-recoil-control.2000947.v2',producer=io.pin(__file__),reader=io.pin(Path(__file__).with_name('readonly_live_server_recoil_2000947_v1.py')),
        profile=io.pin(io.SCRATCH/'live-server-recoil-profile-2000947-v1.json'),model=io.pin(model),cases=cases,
        model_inputs=[io.pin(Path(__file__).parents[1]/name)for name in('live_server_recoil_values_2000947_v1.py',
            'recoil_evaluator_values_2000947_v1.py','recoil_cache_values_2000947_v1.py','recoil_clock_values_2000947_v1.py',
            'native_qangle_blend_2000947_v1.py','source_aim_values_v1.py')],
        position=[-1947,-965,-400],fire_start_seconds=.8,fire_release_seconds=1.4,release_all_seconds=3.5,duration_seconds=4.,
        policy=dict(minimum_eligible_per_case=20,minimum_nonzero_recoil_per_case=10,nonzero_recoil_degrees=.01,
            maximum_angle_error_degrees=.002,require_all_eligible_pass=True,required_cases=[c['name']for c in cases],
            eligibility=['same simulation/global tick','previous aim yaw equals current aim yaw','outer paired records','immediately preceding observed server tick','same server generations','damage bypass inactive','finite bounded supported clock/evaluator domain']),
        parent_attempt='live-server-recoil-control-2000947-v1',reason='The unchanged same-snapshot hypothesis fails at31firing transitions. Prior-tick diagnostic keeps all rows and isolates five missing-history failures. New acquisition tests prior bases with actual current clock, preserving limits and refusing absent immediately preceding ticks.',requested_wall_input_is_source_tick=False,native_functions_called=False,frames_saved=0,conversion_qualified=False)
    if plan_path.exists():io.require(io.document(plan_path)[1]==plan,'Exact predeclared plan required')
    else:
        with plan_path.open('x',encoding='utf8')as f:json.dump(plan,f,indent=2)
    plan_ref=io.pin(plan_path)
    if a.prepare_only:print(json.dumps(dict(plan=plan_ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        io.require(observer.server_recoil_ref==plan['profile'],'Exact declared server recoil reader required')
        send('sv_infinite_ammo 1');read(.2)
        report['live_server_recoil']=dict(plan=plan_ref,server_module=observer.server_module,profile=observer.server_recoil_ref,
            windows=[],fps_controls=[],settings_restored=False,updater_calls_observed=False);save()
    def run(observer,send,read,report,save):
        result=report['live_server_recoil'];controls=result['fps_controls'];apply(send,read,120,controls);save()
        try:
            local=observer.local_player()
            for case in cases:
                send(*RELEASE,'yaw 0 1 1','slot1','setpos -1947 -965 -400','setang '+' '.join(str(v)for v in case['view']));read(.8)
                window=dict(case=case['name'],rows=[],commands=[],refusals={});result['windows'].append(window);save()
                steps=[(0.,case['movement']),(.8,['+attack']),(1.4,['-attack']),(3.5,list(RELEASE))]
                started=time.monotonic();at=0;last=None;refusals=collections.Counter()
                while True:
                    elapsed=time.monotonic()-started;io.require(elapsed<=4.3,'Bounded recoil trial overrun')
                    while at<len(steps)and steps[at][0]<=elapsed:
                        requested,commands=steps[at]
                        if commands:send(*commands)
                        window['commands'].append(dict(requested_seconds=requested,sent_elapsed_seconds=time.monotonic()-started,commands=commands));at+=1
                    if elapsed>=4:break
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'],row['state_hex'],row['server_recoil']['service_hex'])
                        if key!=last:window['rows'].append(dict(elapsed_wall_seconds=time.monotonic()-started,**row));last=key
                    except(ValueError,OSError)as error:refusals[str(error)]+=1
                    read(.002)
                window['refusals']=dict(refusals);save();io.require(at==len(steps)and len(window['rows'])>=20,'Complete firing trial/20observations required')
        finally:
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls)
            result['settings_restored']=all(c['restored']for c in controls);save()
        io.require(io.pin(plan_path)==plan_ref and all(io.pin(r['path'])==r for r in(plan['producer'],plan['reader'],plan['profile'],plan['model'],*plan['model_inputs'])),'Predeclared capture/model changed')
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
        control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')

if __name__=='__main__':raise SystemExit(main())
