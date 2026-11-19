"""Check every declared braking control against original SourceTV packets.

Packet motion chooses potential reference windows, never a pose envelope.
Actual native eye/scene/body sampler phases still require playback capture.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo
from .audit_body_catchup_source_pilot_v1 import packet_pairs,summarize_window
from .component_source_direction_metrics_2000947_v1 import direction


def summarize(window):
    result=summarize_window(window,2.8);rows=window['rows'];pairs=packet_pairs(rows,2.8)
    landings=[t for t in result['transitions']if t['kind']=='landing'];landing=landings[0]['server_tick']if len(landings)==1 else None
    trace=[]
    for before,after,pair in zip(rows[:-1],rows[1:],pairs,strict=True):
        age=pair['server_pair'][1]-landing if landing is not None else None
        if age is None or not 12<=age<=40:continue
        kin=after['source_kinematics'];speed=kin['planar_step_per_server_tick']
        trace.append(dict(**pair,landing_age_server_ticks=age,speed=speed,
            previous_speed=before['source_kinematics']['planar_step_per_server_tick'],
            speed_change=speed-before['source_kinematics']['planar_step_per_server_tick'],
            direction_degrees=kin['movement_relative_body_degrees'],direction_sector=direction(after),
            eye=after['source_motion']['m_angEyeAngles'],body=after['source_motion']['m_angRotation'],weapon=after['recorded_weapon']))
    result.update(near_brake_packet_trace=trace,packet_trace_is_not_native_sampled_motion=True,
        maximum_planar_deceleration=max((-r['speed_change']for r in trace),default=None),
        moving_sectors=dict(collections.Counter(r['direction_sector']for r in trace)),
        ak_deploy_pair_count=sum(r['ak_deploy_both_packets']for r in trace))
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','timeline','motion','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);pr,policy=io.document(args.policy);tr,timeline=document(args.timeline);mr,motion=document(args.motion)
    plan_ref,plan=io.document(policy['plan']['path']);cr,control=document(motion['control']['path']);sr,support=document(policy['source_support']['path'])
    io.require(policy['schema']=='braking-source-only-pilot.2000947.v1'and plan_ref==policy['plan']and sr==policy['source_support']
        and timeline['control']==motion['control']==cr and timeline['source']==motion['source']==control['recorded_demo']
        and motion['timeline']==tr and timeline['plan']==plan_ref==control['planned_weapon_control']['plan'],
        'Exact declared plan/control/source timeline and motion required')
    source=motion['source'];io.require(pin_demo(source['path'])==source,'Original SourceTV recording changed')
    io.require(control['state']=='observations_collected'and control['owned_process_closed']and control['process_exit_code']==0
        and control['runtime_unchanged']and control['sources_unchanged']and control['planned_weapon_control']['settings_restored']
        and control['frames_saved']==0 and not control['dll_injection']and control['process_memory_writes']==control['engine_function_calls']==0
        and not policy['calibration_admission']and not policy['existing_calibration_or_thresholds_changed']and not policy['candidate_changed']
        and not timeline['offset_fitted']and not motion['offset_fitted'],'Closed restored numeric-only genuine acquisition required')
    expected=[(name,repeat)for name in policy['ordered_cases']for repeat in range(policy['repeats_per_case'])]
    io.require(len(expected)==policy['total_windows']==18 and
        [(w['case'],w['repeat'])for w in motion['windows']]==expected==[(w['case'],w['repeat'])for w in timeline['windows']],
        'Every declared case and repeat must remain')
    windows=[summarize(w)for w in motion['windows']]
    for tw,mw in zip(timeline['windows'],motion['windows'],strict=True):
        io.require([(r['tick'],r['server_tick'],r['recorded_weapon'])for r in mw['rows']]==
            [(r['tick'],r['server_tick'],r)for r in tw['rows']],'All original packet identities/clocks must agree')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase braking report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(pr,tr,mr,plan_ref,cr,sr):io.require(io.pin(ref['path'])==ref,'Braking audit input changed')
    result=dict(schema='braking-source-pilot-outcome.v1',producer=io.pin(__file__),policy=pr,plan=plan_ref,timeline=tr,motion=mr,control=cr,source=source,source_support=sr,
        windows=windows,total_packet_rows=sum(w['packet_rows']for w in windows),all18windows_retained=True,
        every_window_jumped_and_landed=all(w['one_takeoff_and_landing']for w in windows),
        actual_sampled_motion_qualified=False,source_graph_generation_time_qualified=False,
        existing130references_preserved=True,candidate_changed=False,thresholds_changed=False,
        calibration_admission=False,native_pose_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),windows=18,packet_rows=result['total_packet_rows'],all_jumped_and_landed=result['every_window_jumped_and_landed'],
        controls=[dict(case=w['case'],repeat=w['repeat'],deceleration=w['maximum_planar_deceleration'],sectors=w['moving_sectors'])for w in windows])))


if __name__=='__main__':main()
