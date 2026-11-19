"""Compare complete paired server inputs with the predeclared effective-Aim model."""
import argparse
import collections
import json
from pathlib import Path
import struct
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .live_server_recoil_values_2000947_v1 import evaluate

def cold_decode(row):
    r=row['server_recoil'];raw=bytes.fromhex(r['service_hex']);state=bytes.fromhex(row['state_hex'])
    io.require(len(raw)==0xe8 and len(state)==0xe0 and struct.unpack_from('<Q',raw,0x38)[0]==row['pawn']
        and struct.unpack_from('<Q',state,0x48)[0]==row['pawn'],'Original complete service/state and owner required')
    expected=dict(predictable=dict(angle=list(struct.unpack_from('<3f',raw,0x50)),velocity=list(struct.unpack_from('<3f',raw,0x5c)),
        time=dict(tick=struct.unpack_from('<i',raw,0x48)[0],fraction=struct.unpack_from('<f',raw,0x4c)[0])),
        unpredictable=dict(angle=list(struct.unpack_from('<3f',raw,0xa4)),time=dict(tick=struct.unpack_from('<i',raw,0xa0)[0],fraction=0.)))
    io.require(all(r[k]==v for k,v in expected.items()),'Every recoil input must cold-decode exactly')
    clock=bytes.fromhex(r['global_clock_hex']);io.require(len(clock)==16 and struct.unpack_from('<i',clock)[0]==r['global_tick']==row['global_tick_candidate']
        and struct.unpack_from('<f',clock,12)[0]==r['global_fraction'],'Original clock bytes required')
    damage=bytes.fromhex(r['damage_hex'])if r['damage_hex']else None
    io.require((struct.unpack_from('<I',damage,0x18)[0]if damage else 0)==r['damage_bypass_raw'],'Original bypass flag required')
    if r['rules']:
        rules=r['rules'];total,start,paused=struct.unpack_from('<iiB',bytes.fromhex(rules['raw12_hex']))
        io.require((total,start,bool(paused))==(rules['total_paused_ticks'],rules['pause_start_tick'],rules['game_paused'])and paused in(0,1),'Original pause clock bytes required')
    for name,offset in dict(previous_aim_yaw=0x30,aim_yaw=0xc4,aim_pitch=0xc8).items():
        io.require(struct.unpack_from('<f',state,offset)[0]==row['values'][name],'Original Aim bytes required')

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for k in('control','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);cr,control=document(a.control);live=control['live_server_recoil'];pr,plan=io.document(live['plan']['path']);policy=plan['policy']
    io.require(control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0
        and control['runtime_unchanged']and control['sources_unchanged']and live['settings_restored']and
        control['frames_saved']==0 and not control['dll_injection']and control['process_memory_writes']==control['engine_function_calls']==0,
        'Closed restored unchanged numeric-only acquisition required')
    io.require(pr==live['plan']and plan['profile']==live['profile']and plan['model']==io.pin(Path(evaluate.__code__.co_filename))
        and [w['case']for w in live['windows']]==policy['required_cases']and policy['maximum_angle_error_degrees']==.002
        and policy['minimum_eligible_per_case']==20 and policy['minimum_nonzero_recoil_per_case']==10,
        'Exact predeclared full six-case plan/model/policy required')
    rows=[];windows=[]
    for window in live['windows']:
        observed=window['rows'];io.require(len(observed)>=20 and len(window['commands'])==4,'All prescribed actions/observations required')
        scored=[]
        for source in observed:
            cold_decode(source);reasons=[]
            if source['simulation_tick']!=source['global_tick_candidate']:reasons.append('simulation_global_tick_not_equal')
            if source['values']['previous_aim_yaw']!=source['values']['aim_yaw']:reasons.append('after_update_consistency_not_met')
            if not(source['paired_state_equal']and source['server_recoil']['outer_paired_equal']):reasons.append('outer_pair_not_equal')
            result=dict(case=window['case'],global_tick=source['global_tick_candidate'],simulation_tick=source['simulation_tick'],
                elapsed_wall_seconds=source['elapsed_wall_seconds'],observed_yaw=source['values']['aim_yaw'],observed_pitch=source['values']['aim_pitch'],
                input_eye=source['eye_angles'],owner_world=source['server_recoil']['owner_world'],exclusion_reasons=reasons)
            if not reasons:
                try:prediction=evaluate(source)
                except ValueError as error:reasons.append('outside_declared_model_domain: '+str(error))
                else:
                    errors=dict(yaw=abs(prediction['yaw']-result['observed_yaw']),pitch=abs(prediction['pitch']-result['observed_pitch']))
                    result.update(prediction=prediction,absolute_error=errors,passes=max(errors.values())<=policy['maximum_angle_error_degrees'],
                        nonzero_recoil=max(abs(v)for v in prediction['punch']['angle'])>=policy['nonzero_recoil_degrees'])
            result['eligible']=not reasons;scored.append(result);rows.append(result)
        eligible=[r for r in scored if r['eligible']];active=[r for r in eligible if r['nonzero_recoil']]
        windows.append(dict(case=window['case'],observations=len(observed),eligible=len(eligible),nonzero_recoil=len(active),
            mismatches=sum(not r['passes']for r in eligible),maximum_error=max((max(r['absolute_error'].values())for r in eligible),default=None),
            exclusion_counts=dict(collections.Counter(reason for r in scored for reason in r['exclusion_reasons']))))
    mismatches=[r for r in rows if r['eligible']and not r['passes']]
    floors=all(w['eligible']>=20 and w['nonzero_recoil']>=10 for w in windows)
    io.require(io.pin(a.control)==cr and io.pin(pr['path'])==pr,'Closed acquisition/plan changed')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase audit required');io.ordinary_path(a.out.parent,(io.SCRATCH,))
    result=dict(schema='live-server-recoil-comparison.2000947.v1',producer=io.pin(__file__),control=cr,plan=pr,windows=windows,rows=rows,
        eligible=sum(r['eligible']for r in rows),mismatches=mismatches,coverage_floors_pass=floors,numeric_domain_pass=floors and not mismatches,
        all_observations_retained=True,maximum_angle_error_limit=.002,thresholds_changed=False,updater_calls_observed=False,
        source_old_recoil_transfer_qualified=False,packet_generation_clock_qualified=False,candidate_changed=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),windows=windows,mismatches=len(mismatches),coverage_floors=floors,numeric_domain_pass=result['numeric_domain_pass'])))
    return 0 if result['numeric_domain_pass']else 1

if __name__=='__main__':raise SystemExit(main())
