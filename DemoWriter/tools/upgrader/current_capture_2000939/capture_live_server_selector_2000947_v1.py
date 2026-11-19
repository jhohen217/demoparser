"""Fresh jump/fall/landing selector control after the pulse-meaning correction."""
import argparse
import collections
import json
from pathlib import Path
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..body_selector_values_2000947_v2 import update
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_live_server_selector_2000947_v1 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore
from .capture_live_server_orientation_2000947_v2 import RELEASE


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase selector control required')
    cases=[dict(name=kind+'_'+str(sign),kind=kind,yaw=sign*1280)for kind in('jump_idle','jump_run','fall')for sign in(1,-1)]
    path=Path(str(a.out)+'.plan.json')
    plan=dict(schema='live-server-selector-control.2000947.v1',producer=io.pin(__file__),reader=io.pin(Path(__file__).with_name('readonly_live_server_selector_2000947_v1.py')),
        primitive=io.pin(Path(update.__code__.co_filename)),ground_primitive=io.pin(Path(__file__).parents[1]/'ground_body_values_2000947_v1.py'),
        pulse_profile=io.pin(io.SCRATCH/'air-action-pulse-profile-2000947-v1.json'),cases=cases,duration=2.4,
        policy=dict(minimum_eligible_per_case=40,minimum_air_pairs_per_case=10,minimum_dynamic_air_per_case=1,minimum_departure_per_case=1,
            comparison='Bit exact full state/air action/body yaw for all eligible pairs. Source NET ticks join directly; no offset fitting.',
            jump_input='Only in declared jump cases:recorded rising grounded-to-air departure. Fall cases deliberately send no jump and teleport upward; their pulse is false even though the first height step rises.',
            input_roles='Only network flags/move type and controlled departure pulse are sourced from packets. Prior continuous private state,effective Aim and normal-ground motion/weapon inputs are still native validation roles.'),
        sampling='Yield between observations and drain NetCon every100ms.',frames_saved=0,conversion_qualified=False)
    if path.exists():io.require(io.document(path)[1]==plan,'Exact sealed selector plan required')
    else:
        with path.open('x',encoding='utf8')as f:json.dump(plan,f,indent=2)
    ref=io.pin(path)
    if a.prepare_only:print(json.dumps(dict(plan=ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        io.require(observer.pulse_ref==plan['pulse_profile'],'Exact loaded jump-pulse proof required')
        report['live_server_selector']=dict(plan=ref,pulse_profile=observer.pulse_ref,ground_profile=observer.ground_ref,
            cosine_profile=observer.cosine_ref,cosine_module=observer.cosine_module,windows=[],fps_controls=[],settings_restored=False,conversion_qualified=False);save()
    def run(observer,send,read,report,save):
        result=report['live_server_selector'];controls=result['fps_controls'];apply(send,read,120,controls);save()
        try:
            local=observer.local_player()
            for case in cases:
                send(*RELEASE,'yaw 0 1 1','slot1','setpos -1947 -965 -400','setang 0 0 0');read(.8)
                w=dict(case=case['name'],kind=case['kind'],rows=[],commands=[],refusals={});result['windows'].append(w);save()
                if case['kind']=='fall':steps=[(.35,['setpos -1947 -965 -272'])]
                else:steps=[(.35,['+jump']),(.4,['-jump'])]
                if case['kind']=='jump_run':steps.append((0.,['+forward']))
                steps.extend([(.55,[f"yaw {case['yaw']} 1 1"]),(.7,[f"yaw {-case['yaw']} 1 1"]),(1.2,list(RELEASE))]);steps.sort(key=lambda x:x[0])
                start=time.monotonic();at=0;last=None;next_drain=0.;refused=collections.Counter()
                while True:
                    elapsed=time.monotonic()-start;io.require(elapsed<=2.9,'Bounded selector phase required')
                    while at<len(steps)and steps[at][0]<=elapsed:
                        requested,commands=steps[at];send(*commands);w['commands'].append(dict(requested_seconds=requested,sent_elapsed_seconds=time.monotonic()-start,commands=commands));at+=1
                    if elapsed>=2.4:break
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'],row['state_hex'])
                        if key!=last:w['rows'].append(dict(elapsed_wall_seconds=time.monotonic()-start,**row));last=key
                    except(ValueError,OSError)as error:refused[str(error)]+=1
                    if elapsed>=next_drain:read(.001);next_drain=elapsed+.1
                    else:time.sleep(0)
                w['refusals']=dict(refused);save();io.require(at==len(steps)and len(w['rows'])>=40,'Every prescribed selector command/window required')
        finally:
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls);result['settings_restored']=all(v['restored']for v in controls);save()
        io.require(io.pin(path)==ref and all(io.pin(v['path'])==v for v in(plan['producer'],plan['reader'],plan['primitive'],plan['ground_primitive'],plan['pulse_profile'])),
            'Sealed selector inputs changed')
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
        control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
