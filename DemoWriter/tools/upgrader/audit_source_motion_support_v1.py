"""Describe source-input support without fitting poses or changing a gate.

Read every declared phase/motion/ground parent. Source-only candidate pairs
are a superset of the native gate's eligible pairs: no pose/lifetime metric
filter is applied. A matching broad group is not proof of joint input support.
"""
import argparse
import bisect
import collections
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .source_ground_intents_v1 import load as load_ground
from .source_sampled_aim_v3 import step
from .component_seam_dataset_v1 import direction
from .native_label_seam_screen_v1 import wrapped_step


def first_rows(phase, motion):
    io.require(phase['source']==motion['source'] and phase['observation']==motion['observation']
               and len(phase['rows'])==len(motion['rows']), 'Complete matching source parents required')
    first={}
    for row,original in zip(phase['rows'],motion['rows']):
        annotations=original.get('source_annotations',original)
        first.setdefault(row['label'],(row,annotations))
    return first


def point(before, after, annotations, ground, eligibility):
    aim=step(before,after)['direction_step_degrees_per_observer_tick']
    kinematics=annotations['source_kinematics']
    return dict(label=after['label'],source_packet_label=annotations['source_body_snapshot_label'],
        weapon_class=annotations['recorded_weapon_class'],state=annotations['recorded_weapon_gameplay_state'],
        duck_amount=annotations['source_motion']['m_flDuckAmount'],
        speed=kinematics['planar_step_per_server_tick'],
        speed_bin=bisect.bisect_left(eligibility['root_step_bins'],kinematics['planar_step_per_server_tick']),
        direction_sector=direction(annotations),direction_degrees=kinematics['movement_relative_body_degrees'],
        relative_eye_direction_degrees=kinematics['movement_relative_eye_degrees'],
        sampled_relative_aim_rate=aim,aim_bin=bisect.bisect_left(eligibility['relative_aim_step_bins'],aim),
        ground_context=ground['context'],landing_age=ground['landing_age_server_ticks'])


def ranges(rows):
    return dict(pairs=len(rows),**{name:None if not rows else [min(r[name]for r in rows),max(r[name]for r in rows)]
        for name in ('speed','direction_degrees','relative_eye_direction_degrees','landing_age')},
        negative_direction_pairs=sum(r['direction_degrees']<0 for r in rows),
        nonnegative_direction_pairs=sum(r['direction_degrees']>=0 for r in rows))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','comparison','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);dr,design=io.document(args.design);cr,cal=io.document(args.calibration)
    rr,comparison=document(args.comparison)
    io.require(cal['design']==comparison['design']==dr and comparison['calibration']==cr
        and len(design['training'])==len(cal['references']), 'Exact original sealed source policy required')
    pr,profile=io.document(design['ground_context_profile']['path'])
    io.require(pr==design['ground_context_profile'], 'Exact source-derived landing bound required')
    models={};references=[];points=[]
    for entry,reference in zip(design['training'],cal['references']):
        hr=entry['ground_history']
        if hr['sha256']not in models:
            model,proof=load_ground(hr['path'],pr['path']);models[hr['sha256']]=(model,proof)
        model,proof=models[hr['sha256']]
        io.require(hr==reference['ground_history'] and proof==reference['ground_context_proof'],
                   'Complete unchanged original ground proof required')
        phase_ref,phase=document(entry['phase_audit']['path']);motion_ref,motion=document(entry['audit']['path'])
        io.require(phase_ref==entry['phase_audit']==reference['phase_audit']
            and motion_ref==entry['audit']==reference['audit'], 'Exact source phase and motion references required')
        first=first_rows(phase,motion)
        expected={t for start in entry['starts']for t in range(start,start+32)}
        io.require(set(first)==expected, 'Every declared source window label required')
        references.append(dict(phase=phase_ref,motion=motion_ref,ground=hr,windows=len(entry['starts'])))
        for label,(row,annotations)in first.items():
            if label-1 not in first or any(start<=label<=start+design['eligibility']['seek_warmup_labels']for start in entry['starts']):continue
            ground=model.at_body_sample(row['body_sampler'],proof['declared_interval'])
            previous_ground=model.at_body_sample(first[label-1][0]['body_sampler'],proof['declared_interval'])
            if (ground['context']!='landing_recovery' or previous_ground['context']!='landing_recovery'
                or annotations['recorded_weapon_class']!=design['eligibility']['weapon_class']
                or annotations['recorded_weapon_gameplay_state']!=11
                or annotations['source_motion']['m_flDuckAmount']>design['eligibility']['standing_duck_maximum']):continue
            points.append(dict(reference=entry['name'],**point(first[label-1][0],row,annotations,ground,design['eligibility'])))
    primary=comparison['datasets'][0]
    ar,motion=document(primary['audit']['path']);fr,phase=document(primary['phase_audit']['path'])
    io.require(ar==primary['audit'] and fr==primary['phase_audit'], 'Exact candidate source data required')
    first=first_rows(phase,motion);targets=[]
    for failed in primary['focus_gate']['not_passed_pairs']:
        lo,hi=failed;measured=next(r for r in primary['rows']if(r['previous_demo_label'],r['demo_label'])==(lo,hi))
        target=point(first[lo][0],first[hi][0],first[hi][1],measured['source_ground_context']['after'],design['eligibility'])
        same=[r for r in points if r['aim_bin']==target['aim_bin'] and r['speed_bin']==target['speed_bin']
              and r['direction_sector']==target['direction_sector']]
        # One-source-tick neighborhood derives from the pre-existing declared
        # publication margin; it is not selected using any pose-error value.
        margin=profile['publication_margin_ticks'];age=math.floor(target['landing_age'])
        nearby=[r for r in same if abs(math.floor(r['landing_age'])-age)<=margin]
        closest=None if not same else min(abs((r['direction_degrees']-target['direction_degrees']+180)%360-180)for r in same)
        targets.append(dict(pair=failed,target=target,source_potential_reference_support=ranges(same),
            sealed_group_pairs=cal['groups'][measured['group']]['pairs'],
            closest_source_direction_degrees=closest,one_tick_landing_neighborhood=ranges(nearby),
            neighborhood_points=nearby,source_only_reference_points=same))
    entry=comparison['datasets'][1];er,entry_motion=document(entry['audit']['path']);epr,entry_phase=document(entry['phase_audit']['path'])
    io.require(er==entry['audit'] and epr==entry['phase_audit'],'Complete earlier-entry source parents required')
    early=first_rows(entry_phase,entry_motion);jumps=[]
    for label,(_,annotations)in sorted(early.items()):
        if label-1 not in early:continue
        previous=early[label-1][1];angles=annotations['source_motion']['m_angEyeAngles'];old=previous['source_motion']['m_angEyeAngles']
        delta=max(wrapped_step(a,b)for a,b in zip(angles[:2],old[:2]))
        if delta>design['eligibility']['maximum_eye_angle_step_degrees']:
            jumps.append(dict(label=label,before_source_packet=previous['source_body_snapshot_label'],
                after_source_packet=annotations['source_body_snapshot_label'],before_eye=old,after_eye=angles,max_eye_step=delta))
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase source support audit required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='source-input-support-diagnostic.v1',producer=io.pin(__file__),design=dr,calibration=cr,
        comparison=rr,reference_source_parents=references,total_declared_windows=sum(r['windows']for r in references),
        failed_pairs=targets,earlier_entry_source_eye_jumps=jumps,maximum_entry_source_eye_step=max(r['max_eye_step']for r in jumps),
        source_only_potential_pairs_not_new_calibration_admission=True,measured_bone_values_used=False,
        thresholds_changed=False,failed_gate_replaced=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),source_windows=result['total_declared_windows'],
        failures=[{k:v for k,v in r.items()if k not in ('source_only_reference_points','neighborhood_points')}for r in targets],
        maximum_source_eye_step=result['maximum_entry_source_eye_step'])))


if __name__=='__main__':main()
