"""Fresh normal/noclip/restored control of the private movement-type setter."""
import argparse
import collections
import json
from pathlib import Path
import time
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..actual_move_type_values_2000947_v1 import actual_move_type
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_actual_move_type_2000947_v1 import OwnedReader
from .owned_fps_limit_2000943_v1 import apply,restore
from .capture_live_server_orientation_2000947_v2 import RELEASE


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase actual-type control required')
    plan_path=Path(str(a.out)+'.plan.json')
    plan=dict(schema='actual-move-type-control.2000947.v1',producer=io.pin(__file__),reader=io.pin(Path(__file__).with_name('readonly_actual_move_type_2000947_v1.py')),
        primitive=io.pin(Path(actual_move_type.__code__.co_filename)),profile=io.pin(io.SCRATCH/'actual-move-type-profile-2000947-v1.json'),
        cases=[dict(name='normal',noclip=False),dict(name='noclip',noclip=True),dict(name='restored',noclip=False)],duration=1.8,
        policy=dict(minimum_observations_per_case=40,all_value_predictions_exact=True,each_case_expected_noclip_flag=True,
            minimum_network_actual_differences_in_noclip=10,parent_scope='Only genuinely unparented scenes; parented branches remain statically bound but not natively qualified.'),
        frames_saved=0,conversion_qualified=False)
    if plan_path.exists():io.require(io.document(plan_path)[1]==plan,'Exact sealed actual-type plan required')
    else:
        with plan_path.open('x',encoding='utf8')as stream:json.dump(plan,stream,indent=2)
    plan_ref=io.pin(plan_path)
    if a.prepare_only:print(json.dumps(dict(plan=plan_ref,native_execution=False)));return 0
    def prepare(observer,send,read,report,save):
        io.require(observer.actual_type_ref==plan['profile'],'Exact loaded actual-type profile required')
        report['actual_move_type_control']=dict(plan=plan_ref,windows=[],fps_controls=[],settings_restored=False,conversion_qualified=False);save()
    def run(observer,send,read,report,save):
        result=report['actual_move_type_control'];controls=result['fps_controls'];apply(send,read,120,controls);save();noclip_on=False;local=None
        try:
            local=observer.local_player()
            initial=observer.server_orientation(local)
            io.require(initial['actual_type_inputs']['controller_noclip']is False,'Fresh owned server must start without noclip')
            for case in plan['cases']:
                commands=[*RELEASE,'yaw 0 1 1','setpos -1947 -965 -400','setang 0 0 0']
                if case['noclip']!=noclip_on:commands.append('noclip');noclip_on=case['noclip']
                send(*commands);read(.8)
                window=dict(case=case['name'],expected_noclip=case['noclip'],commands=commands,rows=[],refusals={})
                result['windows'].append(window);save();start=time.monotonic();last=None;next_drain=0.;refused=collections.Counter()
                while time.monotonic()-start<plan['duration']:
                    try:
                        row=observer.server_orientation(local);key=(row['global_tick_candidate'],row['simulation_tick'])
                        if key!=last:
                            row['predicted_actual_move_type']=actual_move_type(**row['actual_type_inputs'])
                            window['rows'].append(row);last=key
                    except(ValueError,OSError)as error:refused[str(error)]+=1
                    elapsed=time.monotonic()-start
                    if elapsed>=next_drain:read(.001);next_drain=elapsed+.1
                    else:time.sleep(0)
                window['refusals']=dict(refused);save()
                io.require(len(window['rows'])>=40,'Predeclared actual-type observation floor failed')
        finally:
            if noclip_on:send('noclip');read(.3)
            send(*RELEASE,'yaw 0 1 1');read(.2);restore(send,read,controls)
            if local is not None:
                final=observer.server_orientation(local);result['restored_controller_noclip']=final['actual_type_inputs']['controller_noclip']
            result['settings_restored']=all(v['restored']for v in controls)and result.get('restored_controller_noclip')is False;save()
        io.require(io.pin(plan_path)==plan_ref and all(io.pin(v['path'])==v for v in(plan['producer'],plan['reader'],plan['primitive'],plan['profile'])),
            'Sealed actual-type inputs changed')
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,capture_family='2000947',
        control_runner=run,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
