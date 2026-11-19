"""Retain all six native air-turn windows and compare missing source domains.

No calibration append or threshold fit. Genuine outliers and uncovered source
groups remain. Matching a group is not continuous-input or source-pose proof.
"""
import argparse
import bisect
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_source_aim_axes_v1 import axes
from .audit_remaining_source_support_v1 import same_axes


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('schedule','candidate-comparison','source-support','source-response','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);sr,schedule=io.document(args.schedule);cr,candidate=document(args.candidate_comparison)
    ur,support=document(args.source_support);rr,response=document(args.source_response)
    calr,cal=document(candidate['calibration']['path']);dr,design=io.document(cal['original_design']['path'])
    io.require(schedule['schema']=='airturn-native-pilot-schedule.2000947.v1'and schedule['original_design']==dr
               and len(schedule['selected'])==6 and len(schedule['batches'])==3 and not schedule['source_pose_outcomes_used']
               and response['outcome']==schedule['outcome']and support['calibration']==calr,'Exact predeclared six-window pilot and frozen candidate/calibration required')
    targets=[r for r in candidate['rows']if r['classification']in ('uncovered_reference_group','outside_observer_time_envelope')]
    io.require(len(targets)==6,'Preserve all six existing full-window target failures')
    counts=collections.Counter();parents=[];rows=[];matches={};rules=design['eligibility']
    for target in targets:
        pair=[target['previous_demo_label'],target['demo_label']]
        source,=[r['target']for r in support['targets']if r['target']['pair']==pair]
        matches[tuple(pair)]=dict(pair=pair,group=target['group'],candidate_classification=target['classification'],candidate_metrics=target['metrics'],
                                 target_source=source,group_pairs=[],axes_driver_pairs=[])
    for batch in schedule['batches']:
        prefix=Path(batch['out']);er,execution=io.document(prefix.with_name(prefix.name+'.execution.json'))
        ar,app=document(prefix.with_name(prefix.name+'.applicability.json'));nr,native=document(app['observation']['path']);pr,phase=document(app['phase']['path'])
        io.require(execution['state']=='complete_diagnostic_checked'and execution['applicability']==ar and app['schedule']==sr
                   and app['unchanged_calibration']==calr and nr==app['observation']and pr==app['phase']and len(app['rows'])==62
                   and native['owned_process_closed']and native['process_exit_code']==0 and native['alias_removed']
                   and native['fps_limit_controls_restored']and native['demo_prediction_control_restored']and app['all32labels_and64samples_per_window'],
                   'Every closed restored native batch, full labels and complete history audits required')
        parents.append(dict(batch=batch['index'],execution=er,applicability=ar,observation=nr,phase=pr));first={}
        for row in phase['rows']:first.setdefault(row['label'],row)
        counts.update(app['classifications'])
        for row in app['rows']:
            rows.append(dict(batch=batch['index'],**row))
            if row['group']is None:continue
            a,b=first[row['previous_demo_label']],first[row['demo_label']]
            eye_a,eye_b=a['eye_sampled_source_angles'],b['eye_sampled_source_angles'];scene_a,scene_b=a['source_scene_sample']['angles'],b['source_scene_sample']['angles']
            driver='eye_unchanged_scene_rotated'if eye_a==eye_b and scene_a!=scene_b else'both_unchanged'if eye_a==eye_b and scene_a==scene_b else'eye_changed'
            for target in matches.values():
                if row['group']!=target['group']:continue
                point=dict(relative_aim=axes(a,b),direction=row['source_sampled_motion']['movement_relative_body_degrees'],
                           aim_bin=bisect.bisect_left(rules['relative_aim_step_bins'],row['source_sampled_relative_aim_step']['direction_step_degrees_per_observer_tick']),
                           speed_bin=bisect.bisect_left(rules['root_step_bins'],row['source_sampled_motion']['planar_step_per_server_tick']),
                           direction_sector=row['sampled_direction_sector'],ground_domain=row['source_ground_context']['domain'])
                witness=dict(batch=batch['index'],pair=[row['previous_demo_label'],row['demo_label']],source_axes=point,driver=driver)
                target['group_pairs'].append(witness)
                if same_axes(point,target['target_source'],rules)and driver==target['target_source']['source_sampler_driver']:target['axes_driver_pairs'].append(witness)
    io.require(len(rows)==186 and len(parents)==3,'Every full32-label pilot window required')
    targets=list(matches.values())
    for target in targets:target.update(group_pair_count=len(target['group_pairs']),axes_driver_pair_count=len(target['axes_driver_pairs']))
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase pilot comparison required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(sr,cr,ur,rr,calr,dr):io.require(io.pin(ref['path'])==ref,'Frozen pilot input changed')
    result=dict(schema='airturn-complete-native-applicability.2000947.v1',producer=io.pin(__file__),schedule=sr,candidate_comparison=cr,
                source_support=ur,source_response=rr,unchanged_calibration=calr,parents=parents,classifications=dict(counts),rows=rows,targets=targets,
                all186pairs_retained=True,all6windows_complete=True,full18native_cohort_qualified=False,
                source_pose_accuracy_qualified=False,continuous_input_coverage_qualified=False,existing130references_preserved=True,
                candidate_changed=False,thresholds_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),classifications=dict(counts),targets=[{k:t[k]for k in('pair','group_pair_count','axes_driver_pair_count')}for t in targets])))


if __name__=='__main__':main()
