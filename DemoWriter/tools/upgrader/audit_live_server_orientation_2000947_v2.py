"""Compare every live server trial to a frozen moving-yaw numeric policy.

Exact comparisons and all excluded/mismatching rows remain. Observed global
ticks are not promoted into proof of an updater call or recipe-generation
clock. This does not change a candidate, calibration or a seam gate.
"""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .body_orientation_values_2000947_v1 import angle_difference,moving_yaw


def evaluate(before,after):
    reasons=[]
    if after['global_tick_candidate']!=before['global_tick_candidate']+1:reasons.append('not_consecutive_observed_global_ticks')
    if any(before[k]!=after[k]for k in('pawn_full_handle','controller_full_handle','pawn','controller')):reasons.append('generation_changed')
    if not all(r['flags']&1 and r['ground_state']==3 and r['current_move_type']==1 and r['flag58']==0 and r['was_on_ground']==1 for r in(before,after)):
        reasons.append('outside_selected_ground_moving_state')
    if any(r['values']['previous_aim_yaw']!=r['values']['aim_yaw']for r in(before,after)):reasons.append('after_update_consistency_not_met')
    v=after['values'];delta=abs(angle_difference(before['values']['body_yaw'],v['aim_yaw']))
    if not(v['horizontal_speed']>0 and v['maxspeed']>0):reasons.append('not_positive_bound_speed')
    if delta>45:reasons.append('outside_initial_difference_bound')
    result=dict(before_global_tick=before['global_tick_candidate'],after_global_tick=after['global_tick_candidate'],
                before_simulation_tick=before['simulation_tick'],after_simulation_tick=after['simulation_tick'],
                previous_body_yaw=before['values']['body_yaw'],inputs=v,observed_body_yaw=v['body_yaw'],initial_absolute_difference=delta,
                exclusion_reasons=reasons,eligible=not reasons)
    if not reasons:
        predicted=moving_yaw(previous_body_yaw=before['values']['body_yaw'],aim_yaw=v['aim_yaw'],horizontal_speed=v['horizontal_speed'],
                             maxspeed=v['maxspeed'],elapsed_seconds=after['fixed_step_seconds'])
        result.update(predicted_body_yaw=predicted,predicted_bits=struct.pack('<f',predicted).hex(),observed_bits=struct.pack('<f',v['body_yaw']).hex(),
                      exact=struct.pack('<f',predicted)==struct.pack('<f',v['body_yaw']),absolute_error=abs(predicted-v['body_yaw']),
                      nontrivial=delta>1 and abs(predicted-before['values']['body_yaw'])>.1)
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('control','policy','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);cr,control=document(args.control);pr,policy=io.document(args.policy)
    planr,plan=io.document(policy['capture_plan']['path']);profile_ref,profile=io.document(policy['profile']['path'])
    live=control['live_server_orientation']
    io.require(control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0 and control['runtime_unchanged']and control['sources_unchanged']
               and control['frames_saved']==0 and not control['dll_injection']and control['process_memory_writes']==control['engine_function_calls']==0
               and live['settings_restored']and live['plan']==planr==policy['capture_plan']and live['profile']==profile_ref==policy['profile']
               and plan['profile']==profile_ref and policy['primitive']==io.pin(Path(moving_yaw.__code__.co_filename)),
               'Exact closed restored original source acquisition, plan, profile and numerical primitive required')
    io.require([w['case']for w in live['windows']]==policy['expected_cases']==[c['name']for c in plan['cases']]
               and policy['minimum_nontrivial_pairs_per_case']==3 and policy['minimum_eligible_pairs_per_case']==5 and policy['minimum_eligible_pairs']==20,
               'Frozen full six-case/dynamic comparison policy required')
    windows=[];all_pairs=[]
    for window in live['windows']:
        rows=window['rows'];io.require(len(rows)>=20 and len(window['commands'])==2+2*len(plan['turn_at_seconds']),'Complete prescribed observed trial required')
        for row in rows:
            raw=bytes.fromhex(row['state_hex']);io.require(len(raw)==0xe0 and struct.unpack_from('<Q',raw,0x48)[0]==row['pawn']
                and row['paired_state_equal']and row['fixed_step_seconds']==profile['fixed_step_seconds']==1/64,'Actual paired server owner and fixed step required')
            for name,offset in dict(previous_aim_yaw=0x30,previous_horizontal_speed=0x34,maxspeed=0xa0,horizontal_speed=0xa4,aim_yaw=0xc4,aim_pitch=0xc8,body_yaw=0xd8).items():
                io.require(struct.unpack_from('<f',raw,offset)[0]==row['values'][name],'Every numerical input must cold-decode from its original record')
        pairs=[dict(case=window['case'],**evaluate(a,b))for a,b in zip(rows,rows[1:])];eligible=[p for p in pairs if p['eligible']];dynamic=[p for p in eligible if p['nontrivial']]
        windows.append(dict(case=window['case'],observations=len(rows),pairs=len(pairs),eligible=len(eligible),exact=sum(p['exact']for p in eligible),
                            nontrivial=len(dynamic),nontrivial_exact=sum(p['exact']for p in dynamic),
                            exclusion_counts=dict(collections.Counter(reason for p in pairs for reason in p['exclusion_reasons']))))
        all_pairs.extend(pairs)
    eligible=[p for p in all_pairs if p['eligible']];mismatches=[p for p in eligible if not p['exact']]
    floors=all(w['eligible']>=5 and w['nontrivial']>=3 for w in windows)and len(eligible)>=20
    for ref in(cr,pr,planr,profile_ref,policy['primitive']):io.require(io.pin(ref['path'])==ref,'Frozen native comparison input changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase live numeric comparison required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='live-server-moving-yaw-comparison.2000947.v2',producer=io.pin(__file__),control=cr,policy=pr,plan=planr,profile=profile_ref,
                windows=windows,rows=all_pairs,all_six_trials_and_pairs_retained=True,eligible_pairs=len(eligible),exact_pairs=len(eligible)-len(mismatches),
                mismatches=mismatches,coverage_floors_pass=floors,maximum_absolute_error=max((p['absolute_error']for p in eligible),default=None),
                numeric_port_matches_this_observed_domain=floors and not mismatches,updater_calls_or_generation_phase_observed=False,
                original_source_to_current_body_mapping_qualified=False,candidate_changed=False,thresholds_changed=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),windows=windows,eligible=len(eligible),mismatches=len(mismatches),coverage_floors=floors,
                         maximum_error=result['maximum_absolute_error'],numeric_domain_pass=result['numeric_port_matches_this_observed_domain'])))


if __name__=='__main__':main()
