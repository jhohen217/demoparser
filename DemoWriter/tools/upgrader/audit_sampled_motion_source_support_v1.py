"""Measure source-only support after exact scene-channel clock reconstruction.

Read all130 original reference windows. This is potential input support, not
pose admission, new calibration, a freshness pass or a candidate repair.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .ground_context_seam_policy_v4 import design_at
from .source_ground_intents_v1 import load as load_ground
from .audit_source_motion_support_v1 import first_rows
from .audit_remaining_source_support_v1 import source_point,same_group,same_axes,bounds
from .source_scene_origin_v1 import motion as sampled_motion


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--backtest-dir',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv);sr,summary=document(args.backtest_dir/'summary.json')
    er,execution=document(args.backtest_dir/'execution.json');pr,policy=document(args.backtest_dir/'policy.json')
    cr,cal=document(args.backtest_dir/'calibration.json');rr,comparison=document(args.backtest_dir/'candidate.comparison.json')
    io.require(execution['state']=='complete_retrospective_diagnostic'and execution['summary']==sr and execution['policy']==pr
        and summary['calibration']==cr and comparison['calibration']==cr and summary['all130_references_checked'],
        'Complete checked full-scope diagnostic required')
    dr,design=design_at(policy['original_design']['path']);io.require(dr==policy['original_design'],'Original design changed')
    profile_ref,profile=io.document(design['ground_context_profile']['path']);io.require(profile_ref==design['ground_context_profile'],'Ground profile changed')
    models={};parents=[];bank=[];refused=collections.Counter();eligibility=design['eligibility']
    def load(entry,motion_ref,phase_ref,origin_ref):
        mr,motion=document(motion_ref['path']);phr,phase=document(phase_ref['path']);origin_pin,origins=document(origin_ref['path'])
        io.require((mr,phr,origin_pin)==(motion_ref,phase_ref,origin_ref)and origins['source_motion_conditioning_qualified']
            and origins['motion']==mr and origins['phase']==phr and origins['source']==motion['source']
            and not origins['native_positions_used_as_input'],'Exact checked original-source sampler parents required')
        first=first_rows(phase,motion);source={}
        for phase_row,origin in zip(phase['rows'],origins['rows'],strict=True):
            io.require((phase_row['label'],phase_row['client_frame'],phase_row['observed_time'])==
                (origin['label'],origin['client_frame'],origin['observed_time']),'Exact sampler/source-position row required')
            source.setdefault(origin['label'],origin)
        ground_ref=entry['ground_history']
        if ground_ref['sha256']not in models:models[ground_ref['sha256']]=load_ground(ground_ref['path'],profile_ref['path'])
        model,proof=models[ground_ref['sha256']]
        io.require(io.pin(ground_ref['path'])==ground_ref and proof['original_source']==motion['source'],'Original source ground identity changed')
        return first,source,model,proof
    def point(lo,hi,first,source,model,proof):
        before=first[lo][0];after,annotations=first[hi]
        changed=dict(annotations,source_kinematics=sampled_motion(before,after,source[lo],source[hi],proof['declared_interval']))
        gb=model.at_body_sample(before['body_sampler'],proof['declared_interval']);ga=model.at_body_sample(after['body_sampler'],proof['declared_interval'])
        return source_point(before,after,changed,gb,ga,eligibility)
    io.require(len(design['training'])==len(cal['references'])==68,'Every original reference required')
    for entry,reference in zip(design['training'],cal['references'],strict=True):
        io.require(entry['audit']==reference['audit']and entry['phase_audit']==reference['phase']and entry['ground_history']==reference['ground_history'],
            'No reference substitution or omission allowed')
        first,source,model,proof=load(entry,entry['audit'],entry['phase_audit'],reference['origin_audit'])
        io.require(set(first)==set(source)=={i for start in entry['starts']for i in range(start,start+32)},'All32 labels in every source window required')
        parents.append(dict(motion=entry['audit'],phase=entry['phase_audit'],ground=entry['ground_history'],origin=reference['origin_audit'],windows=len(entry['starts'])))
        for label,(after,annotations)in sorted(first.items()):
            if label-1 not in first or any(start<=label<=start+eligibility['seek_warmup_labels']for start in entry['starts']):
                refused['source_window_start_or_warmup']+=1;continue
            prior=first[label-1][1]
            if (annotations['recorded_weapon_class']!=eligibility['weapon_class']or
                [prior['recorded_weapon_gameplay_state'],annotations['recorded_weapon_gameplay_state']]not in eligibility['state_pairs']or
                annotations['source_motion']['m_flDuckAmount']>eligibility['standing_duck_maximum']or
                abs(annotations['source_kinematics']['duck_amount_change'])>eligibility['maximum_duck_amount_change']or annotations['source_motion']['m_iHealth']<=0):
                refused['source_state']+=1;continue
            lookback=[first[i][1]for i in range(label-eligibility['source_angle_jump_lookback_labels'],label+1)if i in first]
            if any(row['source_kinematics']['eye_angle_max_step_per_server_tick']>eligibility['maximum_eye_angle_step_degrees']for row in lookback):
                refused['source_eye_jump']+=1;continue
            bank.append(dict(reference=entry['audit'],**point(label-1,label,first,source,model,proof)))
    first,source,model,proof=load(design['candidate_capture'],comparison['audit'],comparison['phase'],comparison['origin_audit']);targets=[]
    for measured in comparison['rows']:
        if measured['group']is None:continue
        target=point(measured['previous_demo_label'],measured['demo_label'],first,source,model,proof)
        coarse=[p for p in bank if same_group(p,target)];axis=[p for p in coarse if same_axes(p,target,eligibility)]
        driver=[p for p in axis if p['source_sampler_driver']==target['source_sampler_driver']]
        early=[p for p in driver if p['landing_age']is not None and target['landing_age']is not None and
            abs(int(p['landing_age']//1)-int(target['landing_age']//1))<=profile['publication_margin_ticks']]
        targets.append(dict(target=target,classification=measured['classification'],coarse_source_pairs=len(coarse),same_axis_signed_sector_pairs=len(axis),
            same_source_sampler_driver_pairs=len(driver),early_matching_driver_pairs=len(early),same_axis_bounds=bounds(axis),
            matching_driver_bounds=bounds(driver),early_matching_driver_bounds=bounds(early),matching_driver_points=driver))
    io.require(sum(p['windows']for p in parents)==130 and len(comparison['rows'])==31,'Full130/31 source scope required')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase output required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='sampled-motion-source-input-support.v1',producer=io.pin(__file__),summary=sr,execution=er,policy=pr,calibration=cr,comparison=rr,
        reference_parents=parents,source_potential_pairs=len(bank),source_refusals=dict(refused),targets=targets,
        actual_scene_source_samples_used=True,native_positions_used_as_input=False,source_potential_support_is_not_native_pose_admission=True,
        original_eye_stance_action_health_filters_retained=True,pose_based_reference_selection=False,thresholds_changed=False,
        fresh_controls_qualified=False,conversion_qualified=False,promoted=False)
    for ref in(sr,er,pr,cr,rr):io.require(io.pin(ref['path'])==ref,'Full diagnostic input changed')
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),potential_pairs=len(bank),remaining=[dict(pair=t['target']['pair'],classification=t['classification'],axis=t['same_axis_signed_sector_pairs'],driver=t['same_source_sampler_driver_pairs'])for t in targets if t['classification']!='within_observer_time_envelope'])))


if __name__=='__main__':main()
