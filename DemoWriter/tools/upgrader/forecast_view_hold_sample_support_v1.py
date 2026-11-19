"""Forecast source support under one explicitly conditional playback phase.

The tested C5 seam uses exact one-packet-delayed body endpoints and held eyes.
This source-only forecast does not assert that a genuine replay will choose
that phase, evaluate the same graph inputs, or pass native pose/accuracy gates.
Every prescribed window is kept, including absent or mismatched source support.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_remaining_source_support_v1 import signed_delta


def conditional_pair(a,b,c):
    io.require(b['server_tick']==a['server_tick']+1 and c['server_tick']==b['server_tick']+1
        and b['previous_packet_label']==a['tick'] and c['previous_packet_label']==b['tick'],
        'Conditional exact one-tick phase requires actual consecutive server packets')
    eye_before,eye_after=b['source_motion']['m_angEyeAngles'],c['source_motion']['m_angEyeAngles']
    body_before,body_after=a['source_motion']['m_angRotation'],b['source_motion']['m_angRotation']
    return dict(displayed_packet_pair=[b['tick'],c['tick']],conditional_body_packet_pair=[a['tick'],b['tick']],
        eye_held_exactly=eye_before==eye_after,body_yaw_step_per_nominal_tick=signed_delta(body_before[1],body_after[1]),
        eye_yaw_step_per_nominal_tick=signed_delta(eye_before[1],eye_after[1]),
        relative_yaw_before=signed_delta(body_before[1],eye_before[1]),relative_yaw_after=signed_delta(body_after[1],eye_after[1]))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('outcome','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);rr,outcome=io.document(args.outcome);mr,motion=document(outcome['motion']['path'])
    dr,design=io.document(outcome['design']['path']);pr,policy=io.document(outcome['policy']['path'])
    io.require(mr==outcome['motion']and dr==outcome['design']and pr==outcome['policy']and outcome['every_window_jumped_and_landed']
        and not outcome['calibration_admission']and len(outcome['windows'])==len(motion['windows'])==policy['total_windows'],
        'Complete source acquisition with every prescribed window required')
    windows=[];rules=design['eligibility'];lower=outcome['source_bin_lower_edge'];upper=rules['relative_aim_step_bins'][outcome['target']['aim_bin']]
    for summary,window in zip(outcome['windows'],motion['windows'],strict=True):
        io.require((summary['case'],summary['repeat'])==(window['case'],window['repeat']),'Original source ordering required')
        landing=[t for t in summary['transitions']if t['kind']=='landing'];io.require(len(landing)==1,'One actual landing per window required')
        landing=landing[0];start=landing['tick']-8;end=start+31;by_label={r['tick']:r for r in window['rows']}
        io.require(set(range(start-2,end+1))<=by_label.keys(),'Complete proposed32-label source window and predecessors required')
        points=[];support=[]
        for label in range(start+rules['seek_warmup_labels']+1,end+1):
            a,b,c=[by_label[i]for i in (label-2,label-1,label)];point=conditional_pair(a,b,c)
            angle=c['source_kinematics']['movement_relative_body_degrees'];speed=c['source_kinematics']['planar_step_per_server_tick']
            lookback=[by_label[i]for i in range(label-rules['source_angle_jump_lookback_labels'],label+1)]
            reasons=[]
            if not point['eye_held_exactly']or not lower<abs(point['body_yaw_step_per_nominal_tick'])<=upper:reasons.append('other_eye_scene_driver_or_rate')
            if not all(row['source_motion']['m_fFlags']&1 for row in (a,b)):reasons.append('body_not_both_grounded')
            if angle is None or not angle<-135:reasons.append('other_signed_direction')
            if not speed<=rules['root_step_bins'][0]:reasons.append('other_speed_bin')
            if any(row['source_kinematics']['eye_angle_max_step_per_server_tick']>rules['maximum_eye_angle_step_degrees']for row in lookback):reasons.append('recent_eye_jump')
            if any(row['recorded_weapon']['class_name']!='CAK47'or row['recorded_weapon']['gameplay_state']!=11
                   or row['source_motion']['m_flDuckAmount']>rules['standing_duck_maximum']or row['source_motion']['m_iHealth']<=0 for row in (b,c)):reasons.append('other_source_state')
            point.update(conditional_body_landing_age=b['server_tick']-landing['server_tick'],source_direction=angle,source_speed=speed,source_forecast_refusals=reasons)
            points.append(point)
            if not reasons:support.append(point)
        windows.append(dict(case=window['case'],repeat=window['repeat'],actual_landing=landing,start=start,end=end,
            all_conditioned_points=points,conditional_negative_backward_support=support,
            conditional_early_support=[p for p in support if 0<=p['conditional_body_landing_age']<=3]))
    io.require(all(io.pin(r['path'])==r for r in (rr,mr,dr,pr)),'Source forecast parent changed')
    report=dict(schema='conditional-source-eye-scene-support-forecast.v1',producer=io.pin(__file__),outcome=rr,motion=mr,design=dr,policy=pr,
        phase_hypothesis='Exact one-server-tick delayed body endpoints; exact current-packet eyes. Not a graph generation clock or a prediction of actual genuine playback phase.',
        hypothesis_native_qualified=False,all_prescribed_windows_kept=True,windows=windows,
        conditional_support_pairs=sum(len(w['conditional_negative_backward_support'])for w in windows),
        conditional_early_pairs=sum(len(w['conditional_early_support'])for w in windows),
        native_pose_values_used=False,thresholds_changed=False,calibration_admission=False,candidate_changed=False,conversion_qualified=False)
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase source forecast required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),windows=len(windows),conditional_support_pairs=report['conditional_support_pairs'],conditional_early_pairs=report['conditional_early_pairs'],native_phase_qualified=False)))


if __name__=='__main__':main()
