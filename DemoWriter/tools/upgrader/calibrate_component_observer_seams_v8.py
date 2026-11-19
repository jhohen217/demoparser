"""Freeze proposed observer-time limits from independently qualified controls.

This is a calibration artifact, not a seam pass or production admission.
Both independent-control and candidate processes must follow this seal.
"""
import argparse
import collections
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .native_reference_binding_2000947_v1 import validate_reference
from .capture_equivalence_2000947_v2 import same_capture,check_capture
from .component_seam_dataset_v10 import load_audit,measured_rows,complete_partitions,check_dependencies
from .observer_time_seam_metrics_v2 import measure,METRICS
from .source_sampled_validation_plan_v2 import validate_training_schedule,validate_window_labels
from .numeric_report_io_v1 import document
from .filter_source_class_audit_v1 import select_source_class,eligible_signature


def calibrate(rows,settings):
    io.require(settings['minimum_pairs_per_group']==30 and settings['minimum_total_covered_pairs']==80,
               'Predeclared30/80reference coverage floors required')
    required={name+'_per_observer_tick'for name in METRICS}
    io.require(set(settings['metric_limits'])==required,'All four observer-time metric families required')
    grouped=collections.defaultdict(list)
    for row in rows:
        if row['group']is not None:grouped[row['group']].append(row)
    result={}
    for group,values in grouped.items():
        limits={}
        for metric,setting in settings['metric_limits'].items():
            ordered=sorted(values,key=lambda row:row['observer_time']['observer_time_metrics'][metric])
            witness=ordered[-1];maximum=witness['observer_time']['observer_time_metrics'][metric]
            io.require(setting['factor']==1.1 and setting['absolute_allowance']==(.01 if 'angle'in metric else .001),
                       'Predeclared factor and dimensional allowance required')
            limits[metric]=dict(reference_maximum=maximum,
                reference_p95=ordered[max(0,(95*len(ordered)+99)//100-1)]['observer_time']['observer_time_metrics'][metric],
                limit=maximum*setting['factor']+setting['absolute_allowance'],
                maximum_witness=dict(reference_audit=witness['reference_audit'],demo_label=witness['demo_label'],
                    previous_demo_label=witness['previous_demo_label'],raw_metrics=witness['observer_time']['raw_metrics'],
                    elapsed_global_seconds=witness['observer_time']['elapsed_global_seconds'],
                    elapsed_nominal_ticks=witness['observer_time']['elapsed_nominal_ticks'],
                    maximum_bone=witness['observer_time']['raw_maximum_bone']))
        result[group]=dict(pairs=len(values),covered=len(values)>=settings['minimum_pairs_per_group'],metric_limits=limits)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--design',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    dr,design=io.document(a.design)
    io.require(design['schema']=='component-observer-time-seam-validation-design.2000947.v4','Explicit proposed validation design required')
    check_dependencies(design['dataset_dependencies'])
    io.require(io.pin(__file__)==design['calibrator'],'Frozen planned calibrator required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase calibration required')
    io.require(design['dataset']==io.pin(Path(__file__).with_name('component_seam_dataset_v10.py')),
               'Frozen component seam dataset producer required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));rows=[];references=[];primary=None;natives=[]
    io.require(io.pin(design['metrics']['path'])==design['metrics'],'Observer-time metric producer changed')
    schedule_ref,schedule=io.document(design['training_schedule']['path'])
    io.require(schedule_ref==design['training_schedule'],'Predeclared training schedule changed')
    validate_training_schedule(schedule,design['training'])
    for entry in design['training']:
        ref,audit,native=load_audit(Path(entry['audit']['path']),Path(entry['phase_audit']['path']));natives.append(native)
        io.require(ref==entry['audit']and audit['source_phase_proof']==entry['phase_audit'],'Planned motion and original-source phase audits required')
        validate_window_labels(native)
        check_capture(native,design['capture_wrappers'])
        io.require(all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows']),
                   'Minimum accepted frame coverage required in every training window')
        qualification=validate_reference(entry,ref,audit,native)
        io.require(qualification==entry['reference_qualification'],'Qualified reference changed')
        if primary is None:primary=native
        else:same_capture(primary,native)
        io.require(all(w['requested_tick']in entry['starts']and w['timescale']==design['candidate_capture']['run_timescale']
            for w in native['running_windows']),'Reference playback plan differs')
        io.require(len(native['running_windows'])==len(entry['starts']),'Complete reference window schedule required')
        current=measured_rows(audit,design['eligibility'],entry['starts'],design['clock_policy'])
        for row in current:row['reference_audit']=ref
        rows.extend(current);references.append(dict(audit=ref,phase_audit=entry['phase_audit'],qualification=qualification,source=audit['source'],
            observation=audit['observation'],recording=audit['candidate'],starts=entry['starts']))
    complete_partitions(natives)
    groups=calibrate(rows,design['calibration']);covered=sum(v['pairs']for v in groups.values()if v['covered'])
    io.require(covered>=design['calibration']['minimum_total_covered_pairs']and covered>0,'Insufficient covered reference pairs')
    io.require(not Path(design['independent_control']['observation']).exists()and
        not Path(design['candidate_capture']['candidate_observation']).exists(),'Calibration must precede independent control and candidate')
    excluded=collections.Counter(row['exclusion']for row in rows if row['exclusion'])
    clock_refusals=collections.Counter(reason for row in rows for reason in row.get('observer_time',{}).get('refusals',[]))
    io.require(all(io.pin(ref['audit']['path'])==ref['audit']and io.pin(ref['phase_audit']['path'])==ref['phase_audit']and (ref['qualification']is None or io.pin(ref['qualification']['path'])==ref['qualification'])
        for ref in references)and io.pin(a.design)==dr,'Calibration inputs changed')
    check_dependencies(design['dataset_dependencies'])
    result=dict(dataset_dependencies=design['dataset_dependencies'],schema='component-observer-time-native-seam-calibration.2000947.v4',producer=io.pin(__file__),
        dataset_producer=io.pin(Path(__file__).with_name('component_seam_dataset_v10.py')),
        metric_producer=design['metrics'],legacy_eligibility_producer=io.pin(Path(__file__).with_name('native_label_seam_screen_v1.py')),
        design=dr,training_schedule=schedule_ref,references=references,groups=groups,covered_pairs=covered,excluded=dict(excluded),clock_refusals=dict(clock_refusals),
        total_boundary_pairs=len(rows),clock_policy=design['clock_policy'],all_four_raw_metrics_retained=True,
        unit='Distance units or angle degrees per one nominal source-tick duration of observed native global elapsed time. This is not an exact bone-evaluation timestamp.',
        raw_failed_gate=design['preserved_raw_failure'],numeric_limits_differ_from_raw_step_gate=True,
        frozen_before_independent_control_and_candidate=True,sealed_at_unix_ns=time.time_ns(),
        independent_control_qualified=False,candidate_seam_qualified=False,production_gate_qualified=False,
        frames_saved=0,conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),covered_pairs=covered,groups={key:dict(pairs=v['pairs'],covered=v['covered'])for key,v in groups.items()},clock_refusals=dict(clock_refusals))))


if __name__=='__main__':main()
