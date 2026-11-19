"""Describe source-input support for every remaining C5 transition.

No bone metric selects a reference or changes a calibration. Native sampler
clocks choose source angle snapshots; their separate eye/scene contributions
remain explicit. Counts here are potential source support, not pose admission.
"""
import argparse
import bisect
import collections
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .ground_context_seam_policy_v4 import design_at
from .source_ground_intents_v1 import load as load_ground
from .audit_source_motion_support_v1 import first_rows
from .audit_source_aim_axes_v1 import axes
from .source_sampled_aim_v3 import step
from .component_seam_dataset_v1 import direction


def signed_delta(a,b):return (b-a+180)%360-180


def source_point(before,after,annotations,ground_before,ground_after,eligibility):
    elapsed=(after['observed_time']-before['observed_time'])*64
    io.require(after['label']==before['label']+1 and elapsed>0,'Consecutive source labels and observed sampler interval required')
    for row in (before,after):
        io.require(not row['measured_bones_used_for_source_aim'] and not row['source_scene_sample']['native_scene_angles_used_as_input'],
                   'Only actual source angles may condition support')
    eye_before,eye_after=before['eye_sampled_source_angles'],after['eye_sampled_source_angles']
    scene_before,scene_after=before['source_scene_sample']['angles'],after['source_scene_sample']['angles']
    eye_step=signed_delta(eye_before[1],eye_after[1])/elapsed
    scene_step=signed_delta(scene_before[1],scene_after[1])/elapsed
    driver=('eye_unchanged_scene_rotated' if eye_before==eye_after and scene_before!=scene_after else
            'both_unchanged' if eye_before==eye_after and scene_before==scene_after else 'eye_changed')
    kin=annotations['source_kinematics'];aim=step(before,after)
    return dict(pair=[before['label'],after['label']],source_packet_label=annotations['source_body_snapshot_label'],
        source_eye=annotations['source_motion']['m_angEyeAngles'],source_body=annotations['source_motion']['m_angRotation'],
        eye_yaw_step_per_observer_tick=eye_step,scene_yaw_step_per_observer_tick=scene_step,source_sampler_driver=driver,
        relative_aim=axes(before,after),aim_rate=aim['direction_step_degrees_per_observer_tick'],
        aim_bin=bisect.bisect_left(eligibility['relative_aim_step_bins'],aim['direction_step_degrees_per_observer_tick']),
        speed=kin['planar_step_per_server_tick'],speed_bin=bisect.bisect_left(eligibility['root_step_bins'],kin['planar_step_per_server_tick']),
        direction=kin['movement_relative_body_degrees'],direction_sector=direction(annotations),
        ground_domain=ground_before['context']+'>'+ground_after['context'],landing_age=ground_after['landing_age_server_ticks'])


def same_group(a,b):
    return all(a[k]==b[k] for k in ('aim_bin','speed_bin','direction_sector','ground_domain'))


def same_axes(a,b,eligibility):
    bins=eligibility['relative_aim_step_bins']
    return same_group(a,b) and all(bisect.bisect_left(bins,a['relative_aim'][name])==bisect.bisect_left(bins,b['relative_aim'][name])
        for name in ('yaw_step_per_observer_tick','pitch_step_per_observer_tick')) and (a['direction']<0)==(b['direction']<0)


def bounds(points):
    fields=('speed','direction','landing_age','eye_yaw_step_per_observer_tick','scene_yaw_step_per_observer_tick')
    return {name:None if not points or any(p[name] is None for p in points) else
            dict(minimum=min(p[name]for p in points),maximum=max(p[name]for p in points)) for name in fields}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','comparison','previous-axis-support','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    dr,design=design_at(args.design);cr,cal=io.document(args.calibration);rr,comparison=document(args.comparison)
    ar,previous=io.document(args.previous_axis_support)
    io.require(cal['design']==comparison['design']==previous['design']==dr and comparison['calibration']==previous['calibration']==cr
               and comparison['mode']=='candidate' and len(cal['references'])==len(design['training']), 'One exact current source/reference design required')
    profile_ref,profile=io.document(design['ground_context_profile']['path'])
    io.require(profile_ref==design['ground_context_profile'],'Ground profile changed')
    parents=[];bank=[];models={};refused=collections.Counter()
    def load(entry,motion_ref,phase_ref,ground_ref):
        mr,motion=document(motion_ref['path']);pr,phase=document(phase_ref['path'])
        io.require(mr==motion_ref and pr==phase_ref,'Exact source motion/phase parent required')
        if ground_ref['sha256'] not in models:models[ground_ref['sha256']]=load_ground(ground_ref['path'],profile_ref['path'])
        model,proof=models[ground_ref['sha256']]
        io.require(io.pin(ground_ref['path'])==ground_ref and proof['original_source']==motion['source'], 'Original source ground identity differs')
        return first_rows(phase,motion),model,proof
    eligibility=design['eligibility']
    for entry,reference in zip(design['training'],cal['references'],strict=True):
        io.require(entry['audit']==reference['audit'] and entry['phase_audit']==reference['phase_audit']
                   and entry['ground_history']==reference['ground_history'], 'No reference omission/substitution permitted')
        first,model,proof=load(entry,entry['audit'],entry['phase_audit'],entry['ground_history'])
        expected={label for start in entry['starts']for label in range(start,start+32)}
        io.require(set(first)==expected,'Complete32-label source windows required')
        parents.append(dict(motion=entry['audit'],phase=entry['phase_audit'],ground=entry['ground_history'],windows=len(entry['starts'])))
        for label,(after,annotations) in sorted(first.items()):
            if label-1 not in first or any(start<=label<=start+eligibility['seek_warmup_labels'] for start in entry['starts']):
                refused['source_window_start_or_warmup']+=1;continue
            before,prior=first[label-1]
            if (annotations['recorded_weapon_class']!=eligibility['weapon_class'] or
                [prior['recorded_weapon_gameplay_state'],annotations['recorded_weapon_gameplay_state']] not in eligibility['state_pairs'] or
                annotations['source_motion']['m_flDuckAmount']>eligibility['standing_duck_maximum'] or
                abs(annotations['source_kinematics']['duck_amount_change'])>eligibility['maximum_duck_amount_change'] or
                annotations['source_motion']['m_iHealth']<=0):
                refused['source_state']+=1;continue
            lookback=[first[i][1] for i in range(label-eligibility['source_angle_jump_lookback_labels'],label+1) if i in first]
            if any(row['source_kinematics']['eye_angle_max_step_per_server_tick']>eligibility['maximum_eye_angle_step_degrees'] for row in lookback):
                refused['source_eye_jump']+=1;continue
            gb=model.at_body_sample(before['body_sampler'],proof['declared_interval'])
            ga=model.at_body_sample(after['body_sampler'],proof['declared_interval'])
            bank.append(dict(reference=entry['audit'],**source_point(before,after,annotations,gb,ga,eligibility)))
    candidate=design['candidate_capture']
    first,model,proof=load(candidate,comparison['audit'],comparison['phase_audit'],candidate['ground_history'])
    targets=[]
    for measured in comparison['rows']:
        if measured['classification'] not in ('uncovered_reference_group','outside_observer_time_envelope'):continue
        lo,hi=measured['previous_demo_label'],measured['demo_label']
        before,after=first[lo][0],first[hi][0];annotations=first[hi][1]
        gb=model.at_body_sample(before['body_sampler'],proof['declared_interval']);ga=model.at_body_sample(after['body_sampler'],proof['declared_interval'])
        target=source_point(before,after,annotations,gb,ga,eligibility)
        coarse=[point for point in bank if same_group(point,target)]
        axis=[point for point in coarse if same_axes(point,target,eligibility)]
        driver=[point for point in axis if point['source_sampler_driver']==target['source_sampler_driver']]
        nearby=[point for point in driver if point['landing_age'] is not None and target['landing_age'] is not None and
                abs(math.floor(point['landing_age'])-math.floor(target['landing_age']))<=profile['publication_margin_ticks']]
        targets.append(dict(target=target,existing_classification=measured['classification'],
            coarse_source_pairs=len(coarse),same_axis_signed_sector_pairs=len(axis),same_source_sampler_driver_pairs=len(driver),
            early_matching_driver_pairs=len(nearby),same_axis_bounds=bounds(axis),matching_driver_bounds=bounds(driver),
            early_matching_driver_bounds=bounds(nearby),matching_driver_points=driver))
    io.require(sum(p['windows']for p in parents)==130 and len(targets)==6,'All130 windows and all six remaining target pairs required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    report=dict(schema='remaining-source-input-support.v1',producer=io.pin(__file__),design=dr,calibration=cr,comparison=rr,
        previous_axis_support=ar,previous_supported_pair=previous['target']['pair'],reference_parents=parents,
        source_potential_pairs=len(bank),source_refusals=dict(refused),targets=targets,
        native_sampler_selection_used=True,measured_bone_values_used=False,source_potential_support_is_not_native_pose_admission=True,
        thresholds_changed=False,reference_windows_changed=False,candidate_changed=False,conversion_qualified=False)
    for path,ref in ((args.design,dr),(args.calibration,cr),(args.comparison,rr),(args.previous_axis_support,ar)):
        io.require(io.pin(path)==ref,'Diagnostic input changed')
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),source_windows=130,targets=[dict(pair=t['target']['pair'],driver=t['target']['source_sampler_driver'],
        coarse=t['coarse_source_pairs'],axis=t['same_axis_signed_sector_pairs'],matching_driver=t['same_source_sampler_driver_pairs'],
        nearby=t['early_matching_driver_pairs'])for t in targets])))


if __name__=='__main__':main()
