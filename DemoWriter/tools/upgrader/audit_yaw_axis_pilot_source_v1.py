"""Measure the declared pilot's source axes without inspecting native bones."""
import argparse
import bisect
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_label_seam_screen_v1 import wrapped_step
from .source_aim_values_v1 import source_angles


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','coverage','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    pr,policy=io.document(args.policy);cr,coverage=io.document(args.coverage)
    mr,motion=io.document(coverage['motion']['path']);tr,timeline=io.document(coverage['timeline']['path'])
    dr,design=io.document(coverage['eligibility_design']['path'])
    rr,control=io.document(motion['control']['path'])
    io.require(coverage['motion']==mr and coverage['timeline']==tr
        and control['planned_weapon_control']['plan']==policy['plan']
        and len(coverage['windows'])==len(motion['windows'])==policy['total_windows']
        and coverage['all_focus_eye_jump_checks_passed'], 'Complete successful source pilot required')
    rules=design['eligibility'];windows=[];total=collections.Counter()
    for forecast,window in zip(coverage['windows'],motion['windows']):
        io.require((forecast['case'],forecast['repeat'])==(window['case'],window['repeat']),
                   'Prescribed pilot ordering required')
        original={r['tick']:r for r in window['rows']}
        aims={label:source_angles(r['source_motion']['m_angEyeAngles'],r['source_motion']['m_angRotation'])
              for label,r in original.items()}
        jumps=[label for label,r in original.items()
               if r['source_kinematics']['eye_angle_max_step_per_server_tick']
                 *r['source_kinematics']['elapsed_server_ticks']>rules['maximum_eye_angle_step_degrees']]
        points=[];local=collections.Counter();refused=collections.Counter()
        for label in range(forecast['start'],forecast['end']+1):
            r=original[label];kin=r['source_kinematics'];sm=r['source_motion'];previous=r['previous_packet_label']
            if label<=forecast['start']+rules['seek_warmup_labels']:
                refused['post_seek_settling_forecast']+=1;continue
            if any(0<=label-j<=rules['source_angle_jump_lookback_labels']for j in jumps):
                refused['recent_eye_angle_jump']+=1;continue
            if not sm['m_fFlags']&1 or sm['m_flDuckAmount']>rules['standing_duck_maximum']:
                refused['other_stance']+=1;continue
            elapsed=kin['elapsed_server_ticks']
            yaw=wrapped_step(aims[previous]['yaw'],aims[label]['yaw'])/elapsed
            pitch=wrapped_step(aims[previous]['pitch'],aims[label]['pitch'])/elapsed
            direction=kin['movement_relative_body_degrees']
            if bisect.bisect_left(rules['relative_aim_step_bins'],yaw)!=5 or not (direction<-135 or direction>=135):
                continue
            io.require(r['recorded_weapon']['class_name']=='CAK47'
                and r['recorded_weapon']['gameplay_state']==11, 'Original AK draw identity required')
            point=dict(label=label,source_server_tick=r['server_tick'],yaw_rate=yaw,pitch_rate=pitch,
                original_eye_step=kin['eye_angle_max_step_per_server_tick']*elapsed,
                direction_degrees=direction,speed=kin['planar_step_per_server_tick'])
            points.append(point);local['negative'if direction<0 else'nonnegative']+=1
        total.update(local)
        windows.append(dict(case=window['case'],repeat=window['repeat'],start=forecast['start'],
            fast_yaw_backward_source_pairs=len(points),signed_direction_counts=dict(local),
            source_potential_points=points,source_forecast_exclusions=dict(refused)))
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase source diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    points=[p for w in windows for p in w['source_potential_points']]
    result=dict(schema='source-yaw-axis-acquisition-pilot-diagnostic.v1',producer=io.pin(__file__),
        policy=pr,coverage=cr,motion=mr,timeline=tr,eligibility_design=dr,closed_control=rr,
        windows=windows,fast_yaw_backward_source_pairs=len(points),signed_direction_counts=dict(total),
        maximum_selected_original_eye_step=max((p['original_eye_step']for p in points),default=None),
        yaw_rate_range=[min(p['yaw_rate']for p in points),max(p['yaw_rate']for p in points)]if points else None,
        source_counts_are_not_native_pair_counts=True,native_sampler_coverage_qualified=False,
        serialized_aim_values_independently_checked=False,all_planned_windows_retained=True,
        calibration_changed=False,candidate_changed=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),pairs=len(points),signed_counts=dict(total),
        max_eye_step=result['maximum_selected_original_eye_step'],yaw_rates=result['yaw_rate_range'])))


if __name__=='__main__':main()
