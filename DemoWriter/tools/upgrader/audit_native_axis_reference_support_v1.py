"""Require source-axis support on actual native-eligible reference pairs.

The existing seam group/metrics remain untouched. A pitch-driven magnitude
group cannot satisfy a fast-yaw requirement. The signed backward sector is
derived from the source that needs validation, never from bone error size.
"""
import argparse
import bisect
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_source_motion_support_v1 import first_rows
from .audit_source_aim_axes_v1 import axes
from .ground_context_seam_policy_v4 import design_at, load_entry
from . import ground_context_seam_dataset_v1 as dataset


def matches(yaw_rate,pitch_rate,direction,eligibility,target):
    bins=eligibility['relative_aim_step_bins']
    return (bisect.bisect_left(bins,yaw_rate)==bisect.bisect_left(bins,target['yaw_rate'])
        and bisect.bisect_left(bins,pitch_rate)==bisect.bisect_left(bins,target['pitch_rate'])
        and (-180<=direction<-135 if target['direction']<0 else 135<=direction<=180))


def points_for(entry,design,target):
    ar,audit,native=load_entry(entry,design)
    phase_ref,phase=document(entry['phase_audit']['path'])
    io.require(phase_ref==entry['phase_audit'],'Exact observed phase parent required')
    first=first_rows(phase,audit)
    measured=dataset.measured_rows(audit,design['eligibility'],entry['starts'],design['clock_policy'])
    points=[]
    for measured_row in measured:
        if measured_row['exclusion']is not None or measured_row['group']is None:continue
        context=measured_row['source_ground_context']
        if not context['qualified'] or context['domain']!='landing_recovery>landing_recovery':continue
        lo,hi=measured_row['previous_demo_label'],measured_row['demo_label']
        io.require(lo in first and hi in first,'Both original observed source endpoints required')
        axis=axes(first[lo][0],first[hi][0]);annotations=first[hi][1]
        kin=annotations['source_kinematics'];direction=kin['movement_relative_body_degrees']
        if bisect.bisect_left(design['eligibility']['root_step_bins'],kin['planar_step_per_server_tick'])!=target['speed_bin']:continue
        if not matches(axis['yaw_step_per_observer_tick'],axis['pitch_step_per_observer_tick'],
                       direction,design['eligibility'],target):continue
        points.append(dict(reference_audit=ar,pair=[lo,hi],direction=direction,
            speed=kin['planar_step_per_server_tick'],landing_age=context['after']['landing_age_server_ticks'],**axis))
    return points


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','policy','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--control-comparison',type=Path)
    args=parser.parse_args(argv)
    dr,design=design_at(args.design);cr,cal=io.document(args.calibration);pr,policy=io.document(args.policy)
    sr,schedule=io.document(design['training_schedule']['path'])
    io.require(cal['design']==dr and schedule['source_policy']==pr
        and policy['preserved_native_windows']==120 and policy['required_additional_training_windows']==10,
        'Exact predeclared130-window axis extension required')
    pilot_ref,pilot=io.document(policy['pilot_policy']['path'])
    support_ref,support=io.document(pilot['source_support']['path'])
    axis_ref,axis=io.document(pilot['source_axes']['path'])
    io.require(pilot_ref==policy['pilot_policy'] and support_ref==axis['support']
        and axis_ref==pilot['source_axes'] and len(support['failed_pairs'])==len(axis['failed_pairs'])==1,
        'Original unchanged failed-source context required')
    old=support['failed_pairs'][0]['target'];original_axis=axis['failed_pairs'][0]['target']
    target=dict(pair=support['failed_pairs'][0]['pair'],yaw_rate=original_axis['yaw_step_per_observer_tick'],
        pitch_rate=original_axis['pitch_step_per_observer_tick'],direction=old['direction_degrees'],
        speed_bin=old['speed_bin'],landing_age=old['landing_age'])
    io.require(len(cal['references'])==len(design['training']), 'Every declared reference required')
    points=[]
    for entry,reference in zip(design['training'],cal['references']):
        io.require(entry['audit']==reference['audit'] and entry['phase_audit']==reference['phase_audit'],
                   'No reference substitution or omitted ancestor permitted')
        points.extend(points_for(entry,design,target))
    bound=policy['additional_support_requirements']['minimum_native_pairs']
    io.require(bound==30,'Predeclared unchanged native-pair coverage floor required')
    # This is the same one-source-tick neighborhood used in the earlier source
    # support diagnostic, not a neighborhood chosen from the ankle's error.
    _,profile=io.document(design['ground_context_profile']['path']);margin=profile['publication_margin_ticks']
    near=[p for p in points if abs(math.floor(p['landing_age'])-math.floor(target['landing_age']))<=margin]
    passed=len(points)>=bound and bool(near)
    control_ref=None;control_points=[]
    if args.control_comparison:
        control_ref,comparison=document(args.control_comparison)
        io.require(comparison['mode']=='landing-control' and comparison['design']==dr
            and comparison['calibration']==cr and comparison['focus_gate']['passed'],
            'Passing full fresh landing control under the same calibration required')
        entry=dict(design['controls']['landing-control'],audit=comparison['audit'],
                   phase_audit=comparison['phase_audit'])
        labels={label for lo,hi in entry['focus_spans']for label in range(lo,hi+1)}
        control_points=[p for p in points_for(entry,design,target)if p['pair'][1]in labels]
        passed=passed and bool(control_points)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase native-axis support evidence required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='native-source-axis-reference-support.v1',producer=io.pin(__file__),design=dr,
        calibration=cr,policy=pr,original_source_support=support_ref,original_source_axes=axis_ref,
        target=target,matched_native_eligible_pairs=len(points),required_pairs=bound,
        early_landing_neighborhood_pairs=len(near),source_tick_neighborhood_margin=margin,
        references=points,passed=passed,old_120_references_retained=True,
        source_sampler_clocks_used=True,measured_bone_values_used_for_axis_selection=False,
        seam_limits_changed=False,independent_control_comparison=control_ref,
        independent_control_axis_points=control_points,
        independent_control_axis_support_qualified=bool(control_ref and control_points),conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),matched_pairs=len(points),early_pairs=len(near),passed=passed)))
    return 0 if passed else 1


if __name__=='__main__':raise SystemExit(main())
