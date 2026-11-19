"""Test a fresh firing cohort with the declared immediately-prior-tick base policy."""
import argparse
import collections
import json
from pathlib import Path
import struct
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .live_server_recoil_values_2000947_v2 import evaluate

from .audit_live_server_recoil_2000947_v1 import cold_decode

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for k in('control','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);cr,control=document(a.control);live=control['live_server_recoil'];pr,plan=io.document(live['plan']['path']);policy=plan['policy']
    io.require(control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0
        and control['runtime_unchanged']and control['sources_unchanged']and live['settings_restored']and
        control['frames_saved']==0 and not control['dll_injection']and control['process_memory_writes']==control['engine_function_calls']==0,
        'Closed restored unchanged numeric-only acquisition required')
    io.require(plan['schema']=='live-server-recoil-control.2000947.v2'and all(io.pin(ref['path'])==ref for ref in plan['model_inputs'])
        and pr==live['plan']and plan['profile']==live['profile']and plan['model']==io.pin(Path(evaluate.__code__.co_filename))
        and [w['case']for w in live['windows']]==policy['required_cases']and policy['maximum_angle_error_degrees']==.002
        and policy['minimum_eligible_per_case']==20 and policy['minimum_nonzero_recoil_per_case']==10,
        'Exact predeclared full six-case plan/model/policy required')
    rows=[];windows=[]
    for window in live['windows']:
        observed=window['rows'];io.require(len(observed)>=20 and len(window['commands'])==4,'All prescribed actions/observations required')
        scored=[];latest_by_tick={}
        for source in observed:
            cold_decode(source);reasons=[]
            previous=latest_by_tick.get(source['global_tick_candidate']-1)
            if source['simulation_tick']!=source['global_tick_candidate']:reasons.append('simulation_global_tick_not_equal')
            if source['values']['previous_aim_yaw']!=source['values']['aim_yaw']:reasons.append('after_update_consistency_not_met')
            if not(source['paired_state_equal']and source['server_recoil']['outer_paired_equal']):reasons.append('outer_pair_not_equal')
            result=dict(case=window['case'],global_tick=source['global_tick_candidate'],simulation_tick=source['simulation_tick'],
                elapsed_wall_seconds=source['elapsed_wall_seconds'],observed_yaw=source['values']['aim_yaw'],observed_pitch=source['values']['aim_pitch'],
                input_eye=source['eye_angles'],owner_world=source['server_recoil']['owner_world'],exclusion_reasons=reasons)
            if not reasons:
                try:prediction=evaluate(source,previous)
                except ValueError as error:reasons.append('outside_declared_model_domain: '+str(error))
                else:
                    errors=dict(yaw=abs(prediction['yaw']-result['observed_yaw']),pitch=abs(prediction['pitch']-result['observed_pitch']))
                    result.update(prediction=prediction,absolute_error=errors,passes=max(errors.values())<=policy['maximum_angle_error_degrees'],
                        nonzero_recoil=max(abs(v)for v in prediction['punch']['angle'])>=policy['nonzero_recoil_degrees'])
            result['eligible']=not reasons;scored.append(result);rows.append(result)
            latest_by_tick[source['global_tick_candidate']]=source
        eligible=[r for r in scored if r['eligible']];active=[r for r in eligible if r['nonzero_recoil']]
        windows.append(dict(case=window['case'],observations=len(observed),eligible=len(eligible),nonzero_recoil=len(active),
            mismatches=sum(not r['passes']for r in eligible),maximum_error=max((max(r['absolute_error'].values())for r in eligible),default=None),
            exclusion_counts=dict(collections.Counter(reason for r in scored for reason in r['exclusion_reasons']))))
    mismatches=[r for r in rows if r['eligible']and not r['passes']]
    floors=all(w['eligible']>=20 and w['nonzero_recoil']>=10 for w in windows)
    io.require(io.pin(a.control)==cr and io.pin(pr['path'])==pr,'Closed acquisition/plan changed')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required');io.ordinary_path(a.out.parent,(io.SCRATCH,))
    result=dict(schema='live-server-recoil-comparison.2000947.v2',producer=io.pin(__file__),control=cr,plan=pr,windows=windows,rows=rows,
        eligible=sum(r['eligible']for r in rows),mismatches=mismatches,coverage_floors_pass=floors,numeric_domain_pass=floors and not mismatches,
        all_observations_retained=True,maximum_angle_error_limit=.002,thresholds_changed=False,updater_calls_observed=False,
        source_old_recoil_transfer_qualified=False,packet_generation_clock_qualified=False,candidate_changed=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),windows=windows,mismatches=len(mismatches),coverage_floors=floors,numeric_domain_pass=result['numeric_domain_pass'])))
    return 0 if result['numeric_domain_pass']else 1

if __name__=='__main__':raise SystemExit(main())
