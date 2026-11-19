"""Retain the complete six-window applicability result and source differences.

Fresh genuine failures remain failures under the unchanged learned envelope.
No samples are appended, no candidate metric is altered and no new limit is
derived here. Source-group agreement is not continuous-input equivalence.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_source_aim_axes_v1 import axes
from .audit_remaining_source_support_v1 import same_axes


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('schedule','candidate-comparison','source-support','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);sr,schedule=io.document(args.schedule);cr,candidate=document(args.candidate_comparison);supportr,support=document(args.source_support)
    target,=[r for r in candidate['rows']if(r['previous_demo_label'],r['demo_label'])==(456,457)]
    target_input,=[r['target']for r in support['targets']if r['target']['pair']==[456,457]]
    calr,cal=document(candidate['calibration']['path']);dr,design=io.document(cal['original_design']['path']);rules=design['eligibility']
    io.require(calr==candidate['calibration']==support['calibration']and schedule['original_design']==dr and
        len(schedule['selected'])==6 and len(schedule['batches'])==3,'Exact complete source-selected six-window scope required')
    all_rows=[];matches=[];parents=[];counts=collections.Counter();failures=[]
    for batch in schedule['batches']:
        prefix=Path(batch['out']);er,execution=io.document(prefix.with_name(prefix.name+'.execution.json'))
        ar,app=document(prefix.with_name(prefix.name+'.applicability.json'));pr,phase=document(app['phase']['path'])
        nr,native=document(app['observation']['path'])
        io.require(execution['state']=='complete_diagnostic_checked'and execution['applicability']==ar and app['schedule']==sr and
            app['unchanged_calibration']==calr and pr==app['phase']and nr==app['observation']and native['owned_process_closed']and native['process_exit_code']==0
            and native['alias_removed']and native['fps_limit_controls_restored']and native['demo_prediction_control_restored']and
            len(app['rows'])==62 and app['all32labels_and64samples_per_window'],'Every closed,restored full native batch required')
        parents.append(dict(batch=batch['index'],execution=er,applicability=ar,phase=pr,native=nr));first={}
        for row in phase['rows']:first.setdefault(row['label'],row)
        counts.update(app['classifications']);previous_motion={r['demo_label']:r['source_sampled_motion']for r in app['rows']}
        for row in app['rows']:
            record=dict(batch=batch['index'],previous_label=row['previous_demo_label'],label=row['demo_label'],group=row['group'],
                exclusion=row['exclusion'],classification=row['classification'],metrics=row['metrics'],observer_time=row.get('observer_time'),source_motion=row['source_sampled_motion'])
            all_rows.append(record)
            if row['classification']=='outside_observer_time_envelope':failures.append(record)
            if row['group']!=target['group']:continue
            a,b=first[row['previous_demo_label']],first[row['demo_label']];eye_a,eye_b=a['eye_sampled_source_angles'],b['eye_sampled_source_angles']
            scene_a,scene_b=a['source_scene_sample']['angles'],b['source_scene_sample']['angles']
            driver='eye_unchanged_scene_rotated'if eye_a==eye_b and scene_a!=scene_b else'both_unchanged'if eye_a==eye_b and scene_a==scene_b else'eye_changed'
            k=row['source_sampled_motion'];point=dict(aim_bin=1,speed_bin=0,direction_sector='backward',
                ground_domain=row['source_ground_context']['domain'],relative_aim=axes(a,b),direction=k['movement_relative_body_degrees'])
            axes_match=same_axes(point,target_input,rules);previous=previous_motion.get(row['previous_demo_label'])
            matches.append(dict(**record,source_axes=point,source_sampler_driver=driver,
                matches_source_axes_and_signed_sector=axes_match,matches_source_axes_driver=axes_match and driver==target_input['source_sampler_driver'],
                previous_sampled_speed=previous['planar_step_per_server_tick']if previous else None,
                speed_change=k['planar_step_per_server_tick']-previous['planar_step_per_server_tick']if previous else None))
    io.require(len(all_rows)==186 and len(parents)==3,'Every declared full32-label window required')
    candidate_previous,=[r for r in candidate['rows']if r['demo_label']==456];target_speed_change=target['source_sampled_motion']['planar_step_per_server_tick']-candidate_previous['source_sampled_motion']['planar_step_per_server_tick']
    speed_changes=[r['speed_change']for r in matches if r['speed_change']is not None]
    result=dict(schema='supported-braking-complete-native-applicability.v1',producer=io.pin(__file__),schedule=sr,candidate_comparison=cr,
        previous_source_support=supportr,unchanged_calibration=calr,parents=parents,all6windows_complete=True,all186pairs_retained=True,
        classifications=dict(counts),rows=all_rows,genuine_outside_envelope_pairs=failures,target_group=target['group'],target_group_pairs=matches,
        target_group_pair_count=len(matches),same_source_axes_signed_sector_count=sum(r['matches_source_axes_and_signed_sector']for r in matches),
        same_source_axes_driver_count=sum(r['matches_source_axes_driver']for r in matches),
        maximum_target_group_joint_step=max(r['observer_time']['observer_time_metrics']['root_relative_max_joint_step_per_observer_tick']for r in matches),
        candidate_target_metrics=target['metrics'],candidate_target_speed_change=target_speed_change,
        fresh_target_group_speed_change_range=[min(speed_changes),max(speed_changes)]if speed_changes else None,
        baseline_envelope_qualified_for_all_new_controls=not failures,continuous_input_coverage_qualified=False,
        source_pose_accuracy_qualified=False,existing130references_preserved=True,candidate_changed=False,thresholds_changed=False,
        calibration_admission=False,fresh_independent_controls_qualified=False,conversion_qualified=False,promoted=False)
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase complete comparison required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(sr,cr,supportr,calr,dr):io.require(io.pin(ref['path'])==ref,'Complete comparison parent changed')
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),classifications=dict(counts),target_group_pairs=len(matches),source_axes_driver=result['same_source_axes_driver_count'],
        maximum_joint=result['maximum_target_group_joint_step'],candidate_speed_change=target_speed_change,fresh_speed_change_range=result['fresh_target_group_speed_change_range'])))


if __name__=='__main__':main()
