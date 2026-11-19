"""Expose resident-packet versus sampled-body motion conditioning differences.

Only observed exact body/scene source endpoints are compared. Fractional,
reset, missing or mismatched clocks remain explicit refusals. No native bone
value selects a source direction, speed bin or replacement calibration group.
"""
import argparse
import bisect
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .component_seam_dataset_v1 import direction


def sampled_fact(phase,facts):
    body=phase['body_sampler'];scene=phase['source_scene_sample']
    if body['classification']!='exact_history_endpoint'or len(body['endpoints'])!=1:
        return None,'body_sampler_is_not_one_exact_endpoint'
    if len(scene['original_source_labels'])!=1 or scene['original_source_ticks']!=body['endpoints']:
        return None,'body_and_scene_source_endpoints_differ'
    if scene['native_scene_angles_used_as_input']or phase['measured_bones_used_for_source_aim']:
        raise ValueError('Native geometry cannot supply source conditioning')
    label,=scene['original_source_labels']
    if label not in facts:return None,'sampled_source_motion_not_in_retained_window'
    return dict(source_label=label,source_server_tick=body['endpoints'][0],**facts[label]),None


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('comparison','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);rr,comparison=document(args.comparison)
    mr,motion=document(comparison['audit']['path']);pr,phase=document(comparison['phase_audit']['path'])
    dr,design=io.document(comparison['design']['path'])
    io.require(mr==comparison['audit']and pr==comparison['phase_audit']and dr==comparison['design']
        and phase['source']==motion['source']and phase['native_demo']==motion['candidate'],
        'Exact same-source complete comparison and sampler audit required')
    facts={};latest={};first={}
    for row in motion['rows']:
        a=row['source_annotations'];label=a['source_body_snapshot_label'];fact={k:a[k]for k in('source_motion','source_kinematics')}
        io.require(label not in facts or facts[label]==fact,'Unique source motion facts for one packet required')
        facts[label]=fact
    for row in phase['rows']:first.setdefault(row['label'],row)
    for row in comparison['rows']:
        latest[row['demo_label']]={k:row[k]for k in('source_motion','source_kinematics')}
    rows=[]
    for measured in comparison['rows']:
        lo,hi=measured['previous_demo_label'],measured['demo_label'];a,ra=sampled_fact(first[lo],facts);b,rb=sampled_fact(first[hi],facts)
        entry=dict(pair=[lo,hi],original_classification=measured['classification'],original_group=measured['group'],
            original_motion=latest[hi],original_direction=direction(latest[hi]),
            original_speed_bin=bisect.bisect_left(design['eligibility']['root_step_bins'],latest[hi]['source_kinematics']['planar_step_per_server_tick']),
            sampled_before=a,sampled_after=b,refusals=[reason for reason in(ra,rb)if reason])
        if not entry['refusals']:
            elapsed=b['source_server_tick']-a['source_server_tick']
            if b['source_label']!=a['source_label']+1 or elapsed!=b['source_kinematics']['elapsed_server_ticks']:
                entry['refusals'].append('sampled_pair_does_not_equal_the_recorded_kinematic_interval')
            else:
                entry.update(sampled_direction=direction(b),
                    sampled_speed_bin=bisect.bisect_left(design['eligibility']['root_step_bins'],b['source_kinematics']['planar_step_per_server_tick']))
                entry.update(direction_sector_changed=entry['sampled_direction']!=entry['original_direction'],
                    speed_bin_changed=entry['sampled_speed_bin']!=entry['original_speed_bin'])
        rows.append(entry)
    target,=[row for row in rows if row['pair']==[435,436]]
    io.require(not target['refusals']and target['sampled_after']['source_label']==435,
               'Actual tested one-tick sample distinction required')
    report=dict(schema='sampled-body-motion-conditioning-diagnostic.v1',producer=io.pin(__file__),comparison=rr,motion=mr,phase=pr,design=dr,
        rows=rows,target=target,total_original_pairs=len(rows),exact_endpoint_pairs=sum(not r['refusals']for r in rows),
        direction_sector_changes=sum(r.get('direction_sector_changed',False)for r in rows),
        speed_bin_changes=sum(r.get('speed_bin_changed',False)for r in rows),
        measured_bone_values_used_for_conditioning=False,original_metrics_and_classifications_changed=False,
        fractional_source_motion_replay_qualified=False,corrected_full130_calibration_qualified=False,
        thresholds_changed=False,calibration_admission=False,candidate_changed=False,conversion_qualified=False,promoted=False)
    io.require(all(io.pin(r['path'])==r for r in(rr,mr,pr,dr)),'Conditioning input changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),pairs=len(rows),exact_pairs=report['exact_endpoint_pairs'],
        direction_changes=report['direction_sector_changes'],target_latest=target['original_direction'],
        target_sampled=target.get('sampled_direction'),original_classifications_changed=False)))


if __name__=='__main__':main()
