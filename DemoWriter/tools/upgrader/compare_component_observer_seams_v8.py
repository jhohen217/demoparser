"""Validate proposed observer-time limits on fresh independent playback.

The raw-step failure remains unchanged. This is a separate, scoped continuity
screen; source pose accuracy, bone timestamp identity and rendering stay open.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .native_reference_binding_2000947_v1 import validate_reference
from .capture_equivalence_2000947_v2 import same_capture,check_capture
from .component_seam_dataset_v10 import load_audit,complete_partitions,check_dependencies
from .component_seam_dataset_v10 import measured_rows
from .source_sampled_validation_plan_v2 import validate_training_schedule,validate_focus,validate_window_labels


def classify(row,groups):
    if row['exclusion']is not None:return 'excluded'
    group=groups.get(row['group'])
    if group is None or not group['covered']:return 'uncovered_reference_group'
    rates=row['observer_time']['observer_time_metrics']
    return 'outside_observer_time_envelope'if any(rates[key]>setting['limit']
        for key,setting in group['metric_limits'].items())else'within_observer_time_envelope'


def focus_gate(rows,spans,required=()):
    wanted={(label-1,label)for first,last in spans for label in range(first,last+1)}
    actual={};duplicates=[]
    for row in rows:
        key=row['previous_demo_label'],row['demo_label']
        if key not in wanted:continue
        if key in actual:duplicates.append(key)
        actual[key]=row
    accepted={key for key,row in actual.items()if row['classification']=='within_observer_time_envelope'}
    missing=wanted-actual.keys();unpassed=wanted-accepted
    return dict(expected_pairs=len(wanted),observed_pairs=len(actual),within_envelope=len(accepted),
        missing_pairs=sorted(missing),not_passed_pairs=sorted(unpassed),duplicate_pairs=duplicates,
        required_pairs_not_passed=[list(pair)for pair in required if tuple(pair)not in accepted],
        passed=not duplicates and not unpassed and all(tuple(pair)in accepted for pair in required))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('mode',choices=['independent-control','candidate'])
    for name in ('design','calibration','audit','phase-audit','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--control-result',type=Path);a=p.parse_args(argv)
    dr,design=io.document(a.design);cr,calibration=io.document(a.calibration)
    io.require(design['schema']=='component-observer-time-seam-validation-design.2000947.v4'and
        io.pin(__file__)==design['comparer'],'Exact planned source-Aim comparer required')
    check_dependencies(design['dataset_dependencies'])
    io.require(calibration['dataset_dependencies']==design['dataset_dependencies'],'Frozen dataset dependency closure required')
    io.require(calibration['schema']=='component-observer-time-native-seam-calibration.2000947.v4'and calibration['design']==dr,
               'Exact frozen observer-time calibration and design required')
    io.require(io.pin(calibration['producer']['path'])==calibration['producer']and
        io.pin(design['metrics']['path'])==design['metrics']and calibration['metric_producer']==design['metrics']and
        calibration['clock_policy']==design['clock_policy'],'Frozen metric/calibration producers changed')
    io.require(calibration['dataset_producer']==design['dataset'],'Exact calibrated dataset producer required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase comparison required')
    io.require(design['dataset']==io.pin(Path(__file__).with_name('component_seam_dataset_v10.py')),
               'Frozen component seam dataset producer required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));ar,audit,native=load_audit(a.audit,a.phase_audit);references=[]
    io.require(audit['source_clock_kind']=='exact_recipe_body_and_typed_component_identity'and audit['source_clock_added_offset']==0,
               'Original source-state join without fitted offset required')
    schedule_ref,schedule=io.document(design['training_schedule']['path'])
    io.require(schedule_ref==design['training_schedule']==calibration['training_schedule'],'Frozen training schedule required')
    validate_training_schedule(schedule,design['training'])
    validate_window_labels(native)
    for entry,ref in zip(design['training'],calibration['references']):
        rr,reference,observation=load_audit(Path(entry['audit']['path']),Path(entry['phase_audit']['path']))
        io.require(rr==entry['audit']==ref['audit']and reference['source_phase_proof']==entry['phase_audit']==ref['phase_audit'],'Frozen reference motion or phase audit changed')
        io.require(validate_reference(entry,rr,reference,observation)==ref['qualification'],'Frozen reference qualification changed')
        same_capture(observation,native);references.append(ref)
    io.require(len(references)==len(design['training'])==len(calibration['references'])and references,
               'Complete frozen reference pool required')
    check_capture(native,design['capture_wrappers'])
    io.require((native['process_birth_filetime']-116444736000000000)*100>calibration['sealed_at_unix_ns'],
               'Owned test process must start after frozen calibration')
    io.require(calibration['producer']==design['calibrator']and
        all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows']),
        'Frozen calibrator and minimum per-window sample coverage required')
    qualification=None;control_ref=None
    if a.mode=='independent-control':
        entry=dict(design['independent_control'])
        io.require(audit['candidate']==entry['reference_recording']and audit['observation']['path']==entry['observation'],
                   'Exact predeclared independent-control recording and observation required')
        if entry.get('reference_kind','genuine')!='genuine':entry['reference_qualification']=io.pin(entry['future_native_qualification'])
        qualification=validate_reference(entry,ar,audit,native)
        io.require(all((audit['source']['bytes'],audit['source']['sha256'])!=(r['source']['bytes'],r['source']['sha256'])
            for r in references),'Held-out control must use a distinct parent source recording')
        starts=entry['starts'];spans=entry['focus_spans'];required=[]
    else:
        io.require(audit['candidate']==design['candidate']and
            audit['observation']['path']==design['candidate_capture']['candidate_observation'],
            'Exact fresh planned candidate required')
        io.require(a.control_result is not None,'Independent-control pass is required before candidate admission')
        control_ref,control=io.document(a.control_result)
        io.require(control['mode']=='independent-control'and control['design']==dr and control['calibration']==cr
            and control['focus_gate']['passed'],'Exact independent-control pass required')
        starts=[design['candidate_capture']['candidate_start']];spans=[design['candidate_capture']['focus_labels']]
        required=design['candidate_capture']['required_focus_pairs']
    io.require(all(w['timescale']==design['candidate_capture']['run_timescale']for w in native['running_windows'])and
        [w['requested_tick']for w in native['running_windows']]==starts,'Exact predeclared playback windows required')
    validate_focus(a.mode,starts,spans,required)
    rows=measured_rows(audit,design['eligibility'],starts,design['clock_policy'])
    for row in rows:row['classification']=classify(row,calibration['groups'])
    gate=focus_gate(rows,spans,required)
    io.require(all(io.pin(ref['path'])==ref for ref in (dr,cr,ar,audit['source_phase_proof'])),'Comparison inputs changed')
    check_dependencies(design['dataset_dependencies'])
    result=dict(dataset_dependencies=design['dataset_dependencies'],schema='component-observer-time-native-seam-comparison.2000947.v4',mode=a.mode,producer=io.pin(__file__),
        design=dr,calibration=cr,audit=ar,phase_audit=audit['source_phase_proof'],candidate=audit['candidate'],reference_qualification=qualification,
        independent_control_result=control_ref,rows=rows,focus_gate=gate,
        classifications=dict(collections.Counter(row['classification']for row in rows)),
        raw_metrics_preserved=True,raw_failed_gate=design['preserved_raw_failure'],
        bone_evaluation_time_qualified=False,source_pose_accuracy_qualified=False,renderer_qualified=False,
        frames_saved=0,conversion_qualified=False,promoted=False,
        scope='Scoped observer-time continuity only,with raw metrics retained and a fresh independent source control. No full source-animation,renderer,first-person,all-action or converter qualification is implied.')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),focus_gate=gate,classifications=result['classifications'])))
    return 0 if gate['passed']else 1


if __name__=='__main__':raise SystemExit(main())
