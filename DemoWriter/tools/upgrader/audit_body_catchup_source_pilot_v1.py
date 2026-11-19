"""Audit the complete ordinary-input pilot using recorded packet clocks.

This diagnostic never admits calibration or predicts native poses. Packet
eye/body changes and the target's displayed source samples are separate clocks.
"""
import argparse
import collections
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v3 import document
from .audit_remaining_source_support_v1 import signed_delta


def packet_pairs(rows, lower_bound):
    io.require(len(rows)>1 and math.isfinite(lower_bound) and lower_bound>0,
               'Ordered packet rows and positive source-bin edge required')
    result=[]
    for before,after in zip(rows,rows[1:]):
        elapsed=after['server_tick']-before['server_tick']
        io.require(type(elapsed)is int and elapsed>0 and after['tick']>before['tick']
                   and after['previous_packet_label']==before['tick']
                   and after['source_kinematics']['elapsed_server_ticks']==elapsed,
                   'Actual consecutive packet clocks required; no fitted offset')
        a,b=before['source_motion'],after['source_motion']
        for r in (a,b):
            for field in ('m_angEyeAngles','m_angRotation'):
                io.require(len(r[field])==3 and all(type(v)in(int,float)and math.isfinite(v)for v in r[field]),
                           'Finite recorded source angles required')
        eye=signed_delta(a['m_angEyeAngles'][1],b['m_angEyeAngles'][1])/elapsed
        body=signed_delta(a['m_angRotation'][1],b['m_angRotation'][1])/elapsed
        io.require(eye==after['source_kinematics']['eye_yaw_change_degrees']/elapsed
                   and body==after['source_kinematics']['body_yaw_change_degrees']/elapsed,
                   'Recorded packet kinematics must reproduce exactly')
        held=a['m_angEyeAngles']==b['m_angEyeAngles']
        both_ak=all(r['recorded_weapon']['class_name']=='CAK47' and r['recorded_weapon']['item']==7
                    and r['recorded_weapon']['gameplay_state']==11 for r in (before,after))
        result.append(dict(pair=[before['tick'],after['tick']],server_pair=[before['server_tick'],after['server_tick']],
            elapsed_server_ticks=elapsed,eye_held_exactly=held,eye_yaw_step_per_server_tick=eye,
            body_yaw_step_per_server_tick=body,body_minus_eye_yaw=signed_delta(b['m_angEyeAngles'][1],b['m_angRotation'][1]),
            grounded=bool(b['m_fFlags']&1),ak_deploy_both_packets=both_ak,
            quiet_eye_fast_body=held and abs(body)>lower_bound,
            quiet_eye_fast_body_ak_deploy=held and abs(body)>lower_bound and both_ak))
    return result


def summarize_window(window, lower_bound):
    rows=window['rows'];pairs=packet_pairs(rows,lower_bound);by_tick={r['tick']:r for r in rows}
    transitions=[]
    for a,b in zip(rows,rows[1:]):
        was,now=bool(a['source_motion']['m_fFlags']&1),bool(b['source_motion']['m_fFlags']&1)
        if was!=now:transitions.append(dict(tick=b['tick'],server_tick=b['server_tick'],kind='landing'if now else'takeoff',
                                            weapon=b['recorded_weapon']))
    landings=[r for r in transitions if r['kind']=='landing']
    landing=landings[0]['server_tick'] if len(landings)==1 else None
    around=[]
    if landing is not None:
        for pair in pairs:
            age=pair['server_pair'][1]-landing
            if -8<=age<=7:
                row=by_tick[pair['pair'][1]]
                around.append(dict(**pair,landing_age_server_ticks=age,eye=row['source_motion']['m_angEyeAngles'],
                    body=row['source_motion']['m_angRotation'],planar_step=row['source_kinematics']['planar_step_per_server_tick'],
                    direction_relative_body=row['source_kinematics']['movement_relative_body_degrees'],weapon=row['recorded_weapon']))
    quiet=[r for r in pairs if r['eye_held_exactly']]
    fast=[r for r in pairs if r['quiet_eye_fast_body']]
    fast_deploy=[r for r in pairs if r['quiet_eye_fast_body_ak_deploy']]
    return dict(case=window['case'],repeat=window['repeat'],packet_rows=len(rows),packet_pairs=len(pairs),
        transitions=transitions,one_takeoff_and_landing=len(transitions)==2 and [r['kind']for r in transitions]==['takeoff','landing'],
        weapon_states=dict(collections.Counter(str(r['recorded_weapon']['gameplay_state'])for r in rows)),
        maximum_eye_step_per_server_tick=max(r['source_kinematics']['eye_angle_max_step_per_server_tick']for r in rows),
        maximum_body_yaw_step_per_server_tick=max(abs(r['body_yaw_step_per_server_tick'])for r in pairs),
        maximum_body_eye_separation=max(abs(r['body_minus_eye_yaw'])for r in pairs),
        quiet_eye_pairs=len(quiet),maximum_quiet_eye_body_step_per_server_tick=max((abs(r['body_yaw_step_per_server_tick'])for r in quiet),default=None),
        quiet_eye_fast_body_pairs=len(fast),quiet_eye_fast_body_ak_deploy_pairs=len(fast_deploy),
        quiet_eye_fast_body_witnesses=fast,near_landing=around)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','timeline','motion','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    pr,policy=io.document(args.policy);tr,timeline=document(args.timeline);mr,motion=document(args.motion)
    plan_ref,plan=io.document(policy['plan']['path']);cr,control=document(motion['control']['path'])
    sr,support=document(policy['source_support']['path']);dr,design=document(support['design']['path'])
    io.require(policy['schema']in('body-catchup-source-only-pilot.2000947.v1','view-stop-source-only-pilot.2000947.v1') and plan_ref==policy['plan']
               and sr==policy['source_support'] and dr==support['design']
               and timeline['control']==motion['control']==cr and timeline['source']==motion['source']==control['recorded_demo']
               and motion['timeline']==tr and timeline['plan']==plan_ref and control['planned_weapon_control']['plan']==plan_ref,
               'Exact same-plan/source packet audit chain required')
    source=motion['source'];io.require(pin_demo(source['path'])==source,'Original SourceTV recording changed')
    io.require(control['state']=='observations_collected' and control['owned_process_closed'] and control['process_exit_code']==0
               and control['runtime_unchanged'] and control['sources_unchanged']
               and control['planned_weapon_control']['settings_restored']
               and control['frames_saved']==0 and not control['dll_injection'] and control['process_memory_writes']==0
               and control['engine_function_calls']==0 and not policy['calibration_admission']
               and not policy['existing_calibration_or_thresholds_changed'] and not policy['candidate_changed']
               and not timeline['offset_fitted'] and not motion['offset_fitted'],
               'Closed restored numeric-only source pilot without calibration/candidate changes required')
    expected=[(name,repeat)for name in policy['ordered_cases']for repeat in range(policy['repeats_per_case'])]
    io.require(len(expected)==policy['total_windows'] and 12<=len(expected)<=18 and
               [(w['case'],w['repeat'])for w in motion['windows']]==expected==[(w['case'],w['repeat'])for w in timeline['windows']],
               'Every declared case/repeat must remain in its original order')
    target=policy['target'];bins=design['eligibility']['relative_aim_step_bins'];lower=bins[target['aim_bin']-1]
    io.require(target['pair']==[435,436] and target['source_sampler_driver']=='eye_unchanged_scene_rotated'
               and target['eye_yaw_step_per_observer_tick']==0 and target['aim_bin']>0,
               'Original held-eye target and unchanged source-bin lower edge required')
    windows=[summarize_window(w,lower)for w in motion['windows']]
    for tw,mw in zip(timeline['windows'],motion['windows'],strict=True):
        io.require([(r['tick'],r['server_tick'],r['recorded_weapon'])for r in mw['rows']]
                   ==[(r['tick'],r['server_tick'],r)for r in tw['rows']], 'All weapon identities and packet clocks must agree')
    refs=[pr,tr,mr,plan_ref,cr,sr,dr]
    io.require(all(io.pin(r['path'])==r for r in refs) and pin_demo(source['path'])==source,'Pilot audit parent changed')
    report=dict(schema='body-catchup-source-pilot-outcome.v1',producer=io.pin(__file__),policy=pr,plan=plan_ref,
        timeline=tr,motion=mr,control=cr,source=source,source_support=sr,design=dr,target=target,
        source_bin_lower_edge=lower,packet_rate_and_target_observer_rate_are_distinct_clocks=True,
        diagnostic_condition='Exact recorded eye hold, abs(recorded body yaw delta / actual server tick interval) > existing source-bin lower edge; no pose admission.',
        windows=windows,total_packet_rows=sum(w['packet_rows']for w in windows),
        quiet_eye_fast_body_pairs=sum(w['quiet_eye_fast_body_pairs']for w in windows),
        quiet_eye_fast_body_ak_deploy_pairs=sum(w['quiet_eye_fast_body_ak_deploy_pairs']for w in windows),
        every_window_jumped_and_landed=all(w['one_takeoff_and_landing']for w in windows),
        existing_five_degree_eye_rule=design['eligibility']['maximum_eye_angle_step_degrees'],
        retained_native_read_refusals=control['refusals'],native_pose_values_used=False,
        engine_version_orientation_convention_difference='Hypothesis only: this ordinary-input pilot cannot isolate format, graph, root-local coordinate choice or driver effects.',
        existing130references_preserved=True,candidate_changed=False,thresholds_changed=False,
        calibration_admission=False,native_pose_qualified=False,conversion_qualified=False,promoted=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),windows=len(windows),packet_rows=report['total_packet_rows'],
        quiet_eye_fast_body_pairs=report['quiet_eye_fast_body_pairs'],every_window_jumped_and_landed=report['every_window_jumped_and_landed'],calibration_admission=False)))


if __name__=='__main__':main()
