"""Record six normal-input live trials with paired server movement-state reads."""
import argparse
import collections
import json
from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_live_server_orientation_2000947_v2 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore


RELEASE=('-forward','-back','-left','-right','-duck','-sprint','-attack','-attack2','-reload','-turnleft','-turnright','-jump')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--prepare-only',action='store_true');args=parser.parse_args(argv)
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase acquisition required')
    plan_path=Path(str(args.out)+'.plan.json');io.ordinary_path(plan_path.parent,(io.SCRATCH,))
    placement_ref,placement=io.document(io.SCRATCH/'source-derived-airturn-control-2000947-v2.plan.json')
    cases=[]
    for sign,axis in (('positive',-1280.),('negative',1280.)):
        source,=[c for c in placement['cases']if c['name']==sign+'_airturn_end_74']
        for repeat in range(3):cases.append(dict(name=sign+'_air_'+str(repeat),movement=['+forward'],yaw=axis,position=source['position'],view=source['view']))
    plan=dict(schema='live-server-airborne-control.2000947.v1',producer=io.pin(__file__),reader=io.pin(Path(__file__).with_name('readonly_live_server_orientation_2000947_v2.py')),
              profile=io.pin(io.SCRATCH/'live-server-orientation-profile-2000947-v1.json'),placement_parent=placement_ref,cases=cases,
              jump_at_seconds=.5,jump_release_at_seconds=.53125,turn_at_seconds=[.75,.9,1.05,1.2],turn_release_at_seconds=[.8,.95,1.1,1.25],
              movement_release_at_seconds=1.6,duration_seconds=2.,requested_input_ticks_claimed=False,frames_saved=0,conversion_qualified=False)
    if plan_path.exists():
        _,previous_plan=io.document(plan_path);io.require(previous_plan==plan,'Exact previously sealed native plan required')
    else:
        with plan_path.open('x',encoding='utf8',newline='')as f:json.dump(plan,f,indent=2);f.write('\n')
    plan_ref=io.pin(plan_path)
    if args.prepare_only:
        print(json.dumps(dict(plan=plan_ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        io.require(observer.server_profile_ref==plan['profile'],'Exact declared server profile required')
        report['live_server_orientation']=dict(plan=plan_ref,server_module=observer.server_module,profile=observer.server_profile_ref,
                                             windows=[],fps_controls=[],settings_restored=False,native_updater_calls_observed=False,conversion_qualified=False);save()
    def run(observer,send,read,report,save):
        result=report['live_server_orientation'];controls=result['fps_controls'];apply(send,read,120,controls);save()
        try:
            local=observer.local_player()
            for case in cases:
                send(*RELEASE,'yaw 0 1 1','slot1','setpos '+' '.join(format(v,'.6f')for v in case['position']),f"setang {case['view']['pitch']:.6f} {case['view']['yaw']:.6f} 0");read(.6)
                window=dict(case=case['name'],rows=[],commands=[],refusals={});result['windows'].append(window);save()
                steps=[(0.,case['movement']),(.5,['+jump']),(.53125,['-jump'])]
                for index,t in enumerate((.75,.9,1.05,1.2)):
                    value=case['yaw'];steps.extend([(t,[f'yaw {value:.6f} 1 1']),(t+.05,['yaw 0 1 1'])])
                steps.append((1.6,list(RELEASE)));steps.sort(key=lambda step:step[0])
                started=time.monotonic();at=0;last=None;refusals=collections.Counter()
                while True:
                    elapsed=time.monotonic()-started;io.require(elapsed<=2.25,'Bounded source-control phase overrun')
                    while at<len(steps)and steps[at][0]<=elapsed:
                        requested,commands=steps[at];send(*commands);window['commands'].append(dict(requested_seconds=requested,sent_elapsed_seconds=time.monotonic()-started,commands=commands));at+=1
                    if elapsed>=2.:break
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'],row['state_hex'])
                        if key!=last:window['rows'].append(dict(elapsed_wall_seconds=time.monotonic()-started,**row));last=key
                    except(ValueError,OSError)as error:refusals[str(error)]+=1
                    read(.002)
                window['refusals']=dict(refusals);save();io.require(at==len(steps)and len(window['rows'])>=20,'All prescribed commands and20genuine state observations required')
        finally:
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls)
            result['settings_restored']=all(c['restored']for c in controls);save()
        io.require(io.pin(plan_path)==plan_ref and all(io.pin(ref['path'])==ref for ref in(plan['producer'],plan['reader'],plan['profile'])),'Live orientation source declaration changed')
    return capture(['--out',str(args.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
                   control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
