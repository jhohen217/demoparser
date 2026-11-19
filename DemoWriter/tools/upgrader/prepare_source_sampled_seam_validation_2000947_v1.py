"""Freeze all50 training windows and the source-selected full207/19 gates."""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import component_seam_dataset_v10 as dataset
from .source_sampled_validation_plan_v2 import validate_training_schedule,validate_focus
from .capture_equivalence_2000947_v2 import admission_only_sources


def write(path,value):
    with path.open('x',encoding='utf8',newline='')as stream:
        json.dump(value,stream,indent=2);stream.write('\n')
    return io.pin(path)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('schedule','selection','out-prefix'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);sr,schedule=io.document(a.schedule);xr,selection=io.document(a.selection)
    io.require(a.out_prefix.is_absolute()and a.out_prefix.is_relative_to(io.SCRATCH),'Dockcase validation prefix required')
    io.ordinary_path(a.out_prefix.parent,(io.SCRATCH,));root=Path(__file__).parent
    paths={name:Path(str(a.out_prefix)+'.'+name+'.json')for name in ('design','independent-plan','candidate-plan')}
    independent=Path(str(a.out_prefix)+'-independent')/'result.json'
    candidate=Path(str(a.out_prefix)+'-candidate')/'result.json'
    io.require(all(not path.exists()for path in [*paths.values(),independent,candidate]),'Fresh future validation outputs required')
    io.require(selection['schema']=='fresh-independent-source-selection.2000947.v1'and selection['source_only']and
        not selection['native_pose_outputs_used']and selection['required_pairs']==207,'Preselected independent source-only scope required')
    admission_only_sources()
    io.require(all(io.pin(ref['path'])==ref for ref in schedule['producers']),'Frozen50-window collection producers changed')
    old_ref,old=io.document(schedule['previous_design']['path'])
    io.require(old_ref==schedule['previous_design'],'Original declared seam policy changed')
    source=selection['source'];training=[]
    for batch in schedule['batches']:
        _,receipt=io.document(batch['output_prefix']+'.batch-result.json')
        io.require(receipt['state']=='reference_batch_checked'and receipt['schedule']==sr and
            all(io.pin(ref['path'])==ref for ref in receipt['reports'].values())and
            (source['bytes'],source['sha256'])!=(batch['source']['bytes'],batch['source']['sha256']),
            'Every declared complete training batch and a distinct fresh independent source required')
        training.append(dict(name=batch['name'],reference_kind='genuine',reference_recording=batch['source'],
            reference_qualification=None,audit=receipt['reports']['motion'],phase_audit=receipt['reports']['phase'],starts=batch['starts']))
    validate_training_schedule(schedule,training)
    starts=selection['starts'];spans=selection['focus_spans'];validate_focus('independent-control',starts,spans,[])
    template_ref,template=io.document(io.SCRATCH/'combined-history-admission-control-2000947-v1.plan.json')
    proof_ref,proof=io.document(io.SCRATCH/'current-source-collector-equivalence-2000947-v1.json')
    io.require(proof['measurement_dependencies_equal']and proof['all_original_controls_equal']and
        proof['actual_reader_identities_preserved']and proof['complete_source_phase_joins_passed'],
        'Actual native V4/V5 measurement-equivalence control required')
    def capture_plan(actual,original,windows,purpose):
        return dict(template,previous=template_ref,source=actual,original_source=original,
            windows=[dict(start=start,end=start+31)for start in windows],purpose=purpose,
            scene_auditor=io.pin(root/'audit_scene_rotation_history_v7.py'),
            full_window_audit_capacity=io.pin(io.SCRATCH/'full-window-history-audit-capacity-2000947-v2.json'),
            source_selection=xr,candidate_run=actual!=original,source_previously_inspected=actual!=source,
            calibration=False,conversion_qualified=False)
    independent_plan=write(paths['independent-plan'],capture_plan(source,source,starts,
        'Fresh independent full nine-window207-pair source control. Native process must start after the shared calibration seal.'))
    original=io.document(io.ROOT/'DemoWriter/reports/build-transition-2000938-20261029/DICER-r22-full-source-boundaries-v1.json')[1]['source']
    candidate_plan=write(paths['candidate-plan'],capture_plan(schedule['candidate'],original,[428],
        'Unchanged C1 full19-pair test, admitted only after the complete independent207-pair gate passes.'))
    design=dict(old,schema='component-observer-time-seam-validation-design.2000947.v4',
        producer=io.pin(__file__),previous_policy=old_ref,sealed_at_unix_ns=time.time_ns(),
        training_schedule=sr,candidate=schedule['candidate'],training=training,
        dataset=io.pin(Path(dataset.__file__)),dataset_dependencies=dataset.dependencies(),
        metrics=io.pin(root/'observer_time_seam_metrics_v2.py'),
        calibrator=io.pin(root/'calibrate_component_observer_seams_v8.py'),
        comparer=io.pin(root/'compare_component_observer_seams_v8.py'),
        capture_equivalence=io.pin(root/'capture_equivalence_2000947_v2.py'),
        capture_wrapper=io.pin(root/'current_capture_2000939/capture_readonly_pose_2000947_v5.py'),
        capture_wrappers=[io.pin(root/'current_capture_2000939'/('capture_readonly_pose_2000947_v'+str(v)+'.py'))for v in (4,5)],
        eligibility=schedule['eligibility'],clock_policy=schedule['clock_policy'],calibration=schedule['calibration'],
        minimum_frames_per_window=schedule['minimum_frames_per_window'],source_selection=xr,
        capture_admission_native_equivalence=proof_ref,independent_capture_plan=independent_plan,candidate_capture_plan=candidate_plan,
        independent_control=dict(reference_kind='genuine',reference_recording=source,starts=starts,focus_spans=spans,
            observation=str(independent),require_fresh_process_after_calibration=True,require_distinct_parent_source_recording=True,
            source_forecast=selection['forecast'],source_selection=xr),
        candidate_capture=dict(schedule['candidate_capture_scope'],candidate_observation=str(candidate)),
        matching_context_reason='All50 declared V4 training windows retained unchanged. V5 changes source admission only, proven against actual source bytes and a full native positive control. Complete nine-window evidence uses an explicit256MiB numeric reader with unchanged parsing/identity guards. Every actual collector/auditor identity remains in its report. Four metrics, actual clock/phase inputs, bins, exclusions,30/80floors,factor1.1,allowances,207independent and19candidate pairs remain unchanged.',
        global_converter_qualified=False,promoted=False)
    validate_focus('candidate',[428],[design['candidate_capture']['focus_labels']],design['candidate_capture']['required_focus_pairs'])
    io.require(all(io.pin(ref['path'])==ref for ref in schedule['producers'])and io.pin(a.schedule)==sr and io.pin(a.selection)==xr,
               'Source selection or frozen collection changed during design construction')
    ref=write(paths['design'],design)
    print(json.dumps(dict(design=ref,independent_plan=independent_plan,candidate_plan=candidate_plan,training_windows=50,independent_pairs=207,candidate_pairs=19)))


if __name__=='__main__':main()
