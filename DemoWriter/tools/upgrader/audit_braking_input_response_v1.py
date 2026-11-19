"""Measure synchronous original-packet input response, without pose admission.

Packet eye/body fields share a source publication here. Actual playback uses
independent samplers, so a numeric source-bin match is only potential support.
"""
import argparse
import bisect
import collections
import json
import math
from pathlib import Path
import re

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .source_sampled_aim_v3 import source_relative
from .source_sampled_aim_2000947_v1 import direction as ray
from .component_source_direction_metrics_2000947_v1 import direction
from .audit_component_state_epochs_v4 import declared_interval
from .demo_file_io_v1 import pin_demo


def packet_response(before,after,interval):
    elapsed=after['server_tick']-before['server_tick']
    io.require(interval==1/64 and type(elapsed)is int and elapsed>0 and after['previous_packet_label']==before['tick'],
        'Actual ordered recorded source clocks required')
    relative=[source_relative(r['source_motion']['m_angEyeAngles'],r['source_motion']['m_angRotation'])for r in(before,after)]
    a,b=map(ray,relative);cross=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    change=math.degrees(math.atan2(math.sqrt(sum(v*v for v in cross)),sum(x*y for x,y in zip(a,b))))
    return dict(packet_pair=[before['tick'],after['tick']],server_pair=[before['server_tick'],after['server_tick']],
        elapsed_source_ticks=elapsed,elapsed_seconds=elapsed*interval,source_relative_before=relative[0],source_relative_after=relative[1],
        relative_ray_step_per_source_tick=change/elapsed,eye_before=before['source_motion']['m_angEyeAngles'],
        eye_after=after['source_motion']['m_angEyeAngles'],scene_before=before['source_motion']['m_angRotation'],
        scene_after=after['source_motion']['m_angRotation'],actual_native_sampler_phase_used=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('outcome','design','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.outcome);mr,motion=document(outcome['motion']['path']);ar,plan=io.document(outcome['plan']['path']);dr,design=io.document(args.design)
    io.require(mr==outcome['motion']and ar==outcome['plan']and len(outcome['windows'])==len(motion['windows'])==18
        and outcome['every_window_jumped_and_landed']and not outcome['calibration_admission'],'Complete declared original18-window outcome required')
    io.require(pin_demo(motion['source']['path'])==motion['source'],'Original source changed')
    interval,interval_proof=declared_interval(Path(motion['source']['path']).read_bytes());rules=design['eligibility'];windows=[];all_refusals=collections.Counter()
    for original,window in zip(outcome['windows'],motion['windows'],strict=True):
        io.require((original['case'],original['repeat'])==(window['case'],window['repeat']),'All original windows required')
        case,=[c for c in plan['cases']if c['name']==window['case']]
        amplitudes={abs(int(match[1]))for phase in('warmup','actions')for step in case[phase]for command in step['commands']
            if(match:=re.fullmatch(r'yaw (-?\d+) 1 1',command))and int(match[1])!=0}
        io.require(len(amplitudes)==1,'One explicit input amplitude per measured case required');amplitude,=amplitudes
        landing,=[e for e in original['transitions']if e['kind']=='landing'];rows=[];source_rows=window['rows']
        bins=collections.Counter();refusals=collections.Counter()
        for index,(before,after)in enumerate(zip(source_rows[:-1],source_rows[1:],strict=True),start=1):
            point=packet_response(before,after,interval);age=after['server_tick']-landing['server_tick'];reasons=[]
            if not 12<=age<=40:reasons.append('outside_declared_braking_age_bracket')
            if not all(r['source_motion']['m_fFlags']&1 for r in(before,after)):reasons.append('not_both_grounded')
            if not all(r['recorded_weapon']['class_name']=='CAK47'and r['recorded_weapon']['item']==7 and r['recorded_weapon']['gameplay_state']==11 for r in(before,after)):
                reasons.append('other_weapon_or_action')
            if any(r['source_motion']['m_flDuckAmount']>rules['standing_duck_maximum']or r['source_motion']['m_iHealth']<=0 for r in(before,after)):
                reasons.append('other_stance_or_life')
            if after['source_kinematics']['planar_step_per_server_tick']>rules['root_step_bins'][0]:reasons.append('other_speed_bin')
            if direction(after)!='backward':reasons.append('other_direction_sector')
            lookback=[r for r in source_rows[:index+1]if after['tick']-rules['source_angle_jump_lookback_labels']<=r['tick']<=after['tick']]
            if len(lookback)<rules['source_angle_jump_lookback_labels']+1 or any(r['source_kinematics']['eye_angle_max_step_per_server_tick']>rules['maximum_eye_angle_step_degrees']for r in lookback):
                reasons.append('recent_eye_jump_or_missing_lookback')
            bucket=bisect.bisect_left(rules['relative_aim_step_bins'],point['relative_ray_step_per_source_tick'])
            point.update(landing_age_source_ticks=age,source_direction=after['source_kinematics']['movement_relative_body_degrees'],
                source_speed=after['source_kinematics']['planar_step_per_server_tick'],synchronous_packet_rate_bin=bucket,source_refusals=reasons)
            rows.append(point)
            if not reasons:bins[str(bucket)]+=1
            refusals.update(reasons)
        windows.append(dict(case=window['case'],repeat=window['repeat'],input_amplitude=amplitude,points=rows,
            synchronous_source_bins=dict(bins),source_refusals=dict(refusals)));all_refusals.update(refusals)
    aggregated={}
    for w in windows:
        key=str(w['input_amplitude']);group=aggregated.setdefault(key,collections.Counter());group.update(w['synchronous_source_bins'])
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase input-response report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(orr,mr,ar,dr):io.require(io.pin(ref['path'])==ref,'Input-response parent changed')
    result=dict(schema='braking-original-packet-input-response.v1',producer=io.pin(__file__),outcome=orr,motion=mr,plan=ar,design=dr,source=motion['source'],
        declared_interval=interval,interval_proof=interval_proof,windows=windows,synchronous_source_bins_by_amplitude={k:dict(v)for k,v in aggregated.items()},
        source_refusals=dict(all_refusals),all18windows_retained=True,all_packet_pairs_retained=True,actual_native_sampler_phase_used=False,
        numeric_bin_matches_are_only_potential_support=True,native_pose_values_used=False,thresholds_changed=False,calibration_admission=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),source_bins=result['synchronous_source_bins_by_amplitude'],native_pose_qualified=False)))


if __name__=='__main__':main()
