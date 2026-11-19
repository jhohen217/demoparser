"""Check every predeclared airborne trial against the current copy branch."""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .body_orientation_values_2000947_v2 import airborne_yaw,angle_difference


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('control','policy','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);cr,control=document(args.control);pr,policy=io.document(args.policy);planr,plan=io.document(policy['capture_plan']['path'])
    live=control['live_server_orientation'];profiler,profile=io.document(policy['profile']['path'])
    io.require(control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0
               and control['runtime_unchanged']and control['sources_unchanged']and live['settings_restored']and live['plan']==planr==policy['capture_plan']
               and live['profile']==profiler==plan['profile']
               and control['frames_saved']==0 and not control['dll_injection']and control['process_memory_writes']==control['engine_function_calls']==0,
               'Exact closed restored numeric-only live acquisition required')
    io.require([w['case']for w in live['windows']]==policy['expected_cases']==[c['name']for c in plan['cases']]
               and policy['minimum_airborne_rows_per_case']==20 and policy['minimum_dynamic_pairs_per_case']==2,
               'Complete six-case airborne declaration and fixed floors required')
    windows=[];all_rows=[];dynamic=[];mismatches=[]
    for window in live['windows']:
        source=window['rows'];io.require(len(source)>=20 and len(window['commands'])==12,'Complete prescribed jump/turn trial required')
        checked=[]
        for row in source:
            raw=bytes.fromhex(row['state_hex']);io.require(len(raw)==0xe0 and struct.unpack_from('<Q',raw,0x48)[0]==row['pawn']and row['paired_state_equal'],'Actual paired bound server state required')
            v=row['values'];io.require(struct.unpack_from('<f',raw,0xc4)[0]==v['aim_yaw']and struct.unpack_from('<f',raw,0xd8)[0]==v['body_yaw']
                and raw[0x18]==row['current_move_type']and raw[0x58]==row['flag58'],'Every selected airborne field must cold-decode')
            reasons=[]
            if row['flags']&1:reasons.append('grounded')
            if row['current_move_type']!=2:reasons.append('not_air_move_type')
            if row['flag58']!=0:reasons.append('initialization_not_cleared')
            if v['previous_aim_yaw']!=v['aim_yaw']:reasons.append('after_update_consistency_not_met')
            point=dict(case=window['case'],global_tick=row['global_tick_candidate'],simulation_tick=row['simulation_tick'],
                       pawn_full_handle=row['pawn_full_handle'],aim_yaw=v['aim_yaw'],body_yaw=v['body_yaw'],eligible=not reasons,exclusion_reasons=reasons)
            if not reasons:
                predicted=airborne_yaw(effective_aim_yaw=v['aim_yaw'],initialization_flag=row['flag58'])
                point.update(predicted=predicted,predicted_bits=struct.pack('<f',predicted).hex(),observed_bits=struct.pack('<f',v['body_yaw']).hex(),exact=struct.pack('<f',predicted)==struct.pack('<f',v['body_yaw']))
                if not point['exact']:mismatches.append(point)
            checked.append(point)
        changes=[]
        for a,b in zip(checked,checked[1:]):
            if a['eligible']and b['eligible']and b['global_tick']==a['global_tick']+1 and a['pawn_full_handle']==b['pawn_full_handle']and abs(angle_difference(b['aim_yaw'],a['aim_yaw']))>1:
                changes.append(dict(case=window['case'],ticks=[a['global_tick'],b['global_tick']],aim=[a['aim_yaw'],b['aim_yaw']],body=[a['body_yaw'],b['body_yaw']],exact=a['exact']and b['exact']))
        eligible=[r for r in checked if r['eligible']];windows.append(dict(case=window['case'],observations=len(source),eligible_airborne=len(eligible),exact_airborne=sum(r['exact']for r in eligible),
            dynamic_air_pairs=len(changes),exclusions=dict(collections.Counter(reason for r in checked for reason in r['exclusion_reasons']))))
        all_rows.extend(checked);dynamic.extend(changes)
    floors=all(w['eligible_airborne']>=20 and w['dynamic_air_pairs']>=2 for w in windows)
    for ref in(cr,pr,planr,profiler):io.require(io.pin(ref['path'])==ref,'Frozen airborne input changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase airborne comparison required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='live-server-airborne-yaw-comparison.2000947.v1',producer=io.pin(__file__),control=cr,policy=pr,plan=planr,profile=profiler,primitive=io.pin(Path(airborne_yaw.__code__.co_filename)),
                windows=windows,rows=all_rows,dynamic_pairs=dynamic,mismatches=mismatches,all_six_trials_and_rows_retained=True,
                coverage_floors_pass=floors,airborne_copy_matches_this_observed_domain=floors and not mismatches,
                updater_calls_or_generation_phase_observed=False,legacy_source_recoil_semantics_qualified=False,
                original_source_body_rewrite_qualified=False,candidate_changed=False,thresholds_changed=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),windows=windows,mismatches=len(mismatches),floors=floors,air_domain_pass=result['airborne_copy_matches_this_observed_domain'])))


if __name__=='__main__':main()
