"""Calibrate and validate separately covered source ground domains.

Original numerical formulas and50settled windows remain. Landing references
are additional declared inputs. Both fresh207-pair controls must pass before
the unchanged19-pair candidate gate; no failed historical result is replaced.
"""
import argparse
import collections
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import ground_context_seam_dataset_v1 as dataset
from .ground_reference_ancestry_v1 import validate_schedule,validate_focus,validate_window_labels,frozen
from .capture_equivalence_2000947_v2 import same_capture,check_capture
from .native_reference_binding_2000947_v1 import validate_reference
from .calibrate_component_observer_seams_v8 import calibrate
from .compare_component_observer_seams_v8 import classify as original_classify,focus_gate
from .numeric_report_io_v3 import document

MODES=('settled-control','landing-control','candidate')


def classify(row,groups):
    if row['exclusion']is None and not row['source_ground_context']['qualified']:
        return 'unqualified_source_ground_history'
    return original_classify(row,groups)


def design_at(path):
    ref,design=io.document(path);root=Path(__file__).parent
    io.require(design['schema']=='ground-context-seam-validation-design.2000947.v1'and
        design['policy_producer']==io.pin(__file__)and design['dataset']==io.pin(Path(dataset.__file__))and
        design['calibration_math']==io.pin(root/'calibrate_component_observer_seams_v8.py')and
        design['comparison_math']==io.pin(root/'compare_component_observer_seams_v8.py')and
        design['required_ground_domains']==list(dataset.REQUIRED_DOMAINS),
        'Exact frozen ground-context policy and unchanged numeric primitives required')
    dataset.check_dependencies(design['dataset_dependencies'])
    io.require(design['scope_validator']==io.pin(root/'ground_reference_ancestry_v1.py'),
               'Frozen complete reference-ancestry validator required')
    context_ref,contexts=io.document(design['source_context_requirements']['path'])
    io.require(context_ref==design['source_context_requirements']and
        design['required_landing_control_groups']==contexts['candidate_source_groups_required']and
        design['required_landing_control_groups'], 'Exact source-context requirements must remain independently exercised')
    sr,schedule=io.document(design['training_schedule']['path'])
    io.require(sr==design['training_schedule'],'Declared complete source schedule changed')
    frozen(sr,schedule)
    validate_schedule(schedule,design['training'])
    return ref,design


def load_entry(entry,design):
    ref,audit,native=dataset.load_audit(entry['audit']['path'],entry['phase_audit']['path'],
        entry['ground_history'],design['ground_context_profile'])
    io.require(ref==entry['audit']and audit['source_phase_proof']==entry['phase_audit'],
               'Complete planned source-motion/phase parents required')
    validate_window_labels(native);check_capture(native,design['capture_wrappers'])
    io.require([w['requested_tick']for w in native['running_windows']]==entry['starts']and
        all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows']),
        'Complete declared windows and per-window accepted sample coverage required')
    io.require(validate_reference(entry,ref,audit,native)==entry['reference_qualification'],
               'Unchanged qualified genuine reference required')
    return ref,audit,native


def domain_coverage(groups):
    result=collections.Counter()
    for key,group in groups.items():
        if group['covered']:result[key.rsplit('|ground_phase:',1)[1]]+=group['pairs']
    return dict(result)


def preserve_settled_groups(previous,current):
    suffix='|ground_phase:settled_grounded>settled_grounded'
    actual={key[:-len(suffix)]:value for key,value in current.items()if key.endswith(suffix)}
    io.require(actual==previous,'Original settled-group counts and every learned numeric limit/witness must remain exact')


def calibrate_design(design_path,out):
    dr,design=design_at(design_path);natives=[];rows=[];references=[];primary=None
    for entry in design['training']:
        ar,audit,native=load_entry(entry,design);natives.append(dict(observation_projection=native.get('observation_projection')))
        if primary is None:primary=native
        else:same_capture(primary,native)
        measured=dataset.measured_rows(audit,design['eligibility'],entry['starts'],design['clock_policy'])
        io.require(all(r['group']is None or r['source_ground_context']['qualified']for r in measured),
                   'Eligible calibration rows with unqualified source history cannot define an envelope')
        for row in measured:row['reference_audit']=ar
        rows.extend(measured);references.append(dict(audit=ar,phase_audit=entry['phase_audit'],
            source=audit['source'],recording=audit['candidate'],observation=audit['observation'],
            ground_history=entry['ground_history'],ground_context_proof=audit['source_ground_proof']))
    dataset.complete_partitions(natives)
    groups=calibrate(rows,design['calibration']);coverage=domain_coverage(groups)
    io.require(all(coverage.get(domain,0)>=80 for domain in dataset.REQUIRED_DOMAINS),
               'Each declared ground domain separately requires80covered pairs and30per group')
    io.require(all(key in groups and groups[key]['covered']for key in design['required_landing_control_groups']),
               'Every target source-context group needs at least30 genuine reference pairs before sealing')
    old_ref,old=io.document(design['preserved_settled_calibration']['path'])
    io.require(old_ref==design['preserved_settled_calibration'],'Historical settled calibration changed')
    preserve_settled_groups(old['groups'],groups)
    io.require(all(not Path(c['observation']).exists()for c in design['controls'].values())and
        not Path(design['candidate_capture']['candidate_observation']).exists(),
        'New calibration must precede both independent controls and candidate capture')
    result=dict(schema='ground-context-native-seam-calibration.2000947.v1',producer=io.pin(__file__),
        design=dr,dataset_dependencies=design['dataset_dependencies'],training_schedule=design['training_schedule'],
        references=references,groups=groups,covered_pairs_by_ground_domain=coverage,
        original_settled_limits_and_witnesses_exact=True,previous_settled_calibration=old_ref,
        total_boundary_pairs=len(rows),exclusions=dict(collections.Counter(r['exclusion']for r in rows if r['exclusion'])),
        clock_policy=design['clock_policy'],all_four_raw_metrics_retained=True,
        frozen_before_both_controls_and_candidate=True,sealed_at_unix_ns=time.time_ns(),
        independent_controls_qualified=False,candidate_qualified=False,conversion_qualified=False,promoted=False)
    dataset.check_dependencies(design['dataset_dependencies']);io.require(io.pin(design_path)==dr,'Frozen design changed')
    write(out,result)
    print(json.dumps(dict(report=io.pin(out),domain_coverage=coverage,original_settled_limits_exact=True)))


def compare_design(mode,design_path,calibration_path,audit_path,phase_path,settled_path,landing_path,out):
    dr,design=design_at(design_path);cr,cal=io.document(calibration_path)
    io.require(cal['schema']=='ground-context-native-seam-calibration.2000947.v1'and cal['design']==dr and
        cal['producer']==io.pin(__file__)and cal['dataset_dependencies']==design['dataset_dependencies']and
        cal['original_settled_limits_and_witnesses_exact'],'Exact frozen contextual calibration required')
    entry=design['candidate_capture']if mode=='candidate'else design['controls'][mode]
    ar,audit,native=dataset.load_audit(audit_path,phase_path,entry['ground_history'],design['ground_context_profile'])
    validate_window_labels(native);check_capture(native,design['capture_wrappers'])
    io.require((native['process_birth_filetime']-116444736000000000)*100>cal['sealed_at_unix_ns'],
               'Fresh owned test process must start after the corrected calibration seal')
    io.require(all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows']),
               'Unchanged per-window sample coverage required')
    for planned,reference in zip(design['training'],cal['references']):
        rr,old,observation=load_entry(planned,design)
        io.require(rr==reference['audit']and old['source_ground_proof']==reference['ground_context_proof'],
                   'Every declared reference must cold-recompute with the same source ground proof')
        same_capture(observation,native)
    io.require(len(design['training'])==len(cal['references']),'Every original and additional reference required')
    controls=[]
    if mode=='candidate':
        for name,path in (('settled-control',settled_path),('landing-control',landing_path)):
            io.require(path is not None,'Both complete fresh control passes are required before candidate admission')
            rr,control=io.document(path)
            io.require(control['mode']==name and control['design']==dr and control['calibration']==cr and
                control['focus_gate']['passed'],'Exact full207-pair pass in each source domain required')
            controls.append(rr)
        io.require(audit['candidate']==design['candidate']and audit['observation']['path']==entry['candidate_observation'],
                   'Exact unchanged planned candidate required')
        starts=[428];spans=[entry['focus_labels']];required=entry['required_focus_pairs']
    else:
        io.require(audit['candidate']==entry['reference_recording']and audit['source']==audit['candidate']and
            audit['observation']['path']==entry['observation']and
            all((audit['source']['bytes'],audit['source']['sha256'])!=(r['source']['bytes'],r['source']['sha256'])for r in cal['references']),
            'Exact fresh genuinely distinct original-source control required')
        io.require(validate_reference(entry,ar,audit,native)is None,'Untouched genuine control required')
        starts=entry['starts'];spans=entry['focus_spans'];required=[]
    validate_focus(mode,starts,spans,required)
    io.require([w['requested_tick']for w in native['running_windows']]==starts,'Full original control/candidate window order required')
    rows=dataset.measured_rows(audit,design['eligibility'],starts,design['clock_policy'])
    for row in rows:
        row['classification']=classify(row,cal['groups'])
        if mode!='candidate'and row['group']is not None and row['source_ground_context']['domain']!=entry['expected_ground_domain']:
            row['classification']='wrong_independent_source_ground_domain'
    gate=focus_gate(rows,spans,required)
    if mode=='landing-control':
        missing=missing_control_groups(rows,spans,design['required_landing_control_groups'])
        gate['required_source_context_groups_missing']=missing
        gate['passed']=gate['passed']and not missing
    result=dict(schema='ground-context-native-seam-comparison.2000947.v1',mode=mode,producer=io.pin(__file__),
        design=dr,calibration=cr,audit=ar,phase_audit=audit['source_phase_proof'],ground_history=entry['ground_history'],
        source_ground_proof=audit['source_ground_proof'],independent_controls=controls,rows=rows,focus_gate=gate,
        classifications=dict(collections.Counter(r['classification']for r in rows)),all_four_raw_metrics_retained=True,
        source_pose_accuracy_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False)
    dataset.check_dependencies(design['dataset_dependencies']);io.require(io.pin(design_path)==dr,'Frozen comparison design changed')
    write(out,result);print(json.dumps(dict(report=io.pin(out),focus_gate=gate,classifications=result['classifications'])))
    return 0 if gate['passed']else 1


def missing_control_groups(rows,spans,required):
    labels={label for lo,hi in spans for label in range(lo,hi+1)}
    observed={row['group']for row in rows if row['demo_label']in labels and
              row['classification']=='within_observer_time_envelope'}
    return sorted(set(required)-observed)


def write(path,value):
    io.require(path.is_absolute()and path.is_relative_to(io.SCRATCH)and not path.exists(),'Fresh Dockcase contextual policy output required')
    io.ordinary_path(path.parent,(io.SCRATCH,))
    with path.open('x',encoding='utf8',newline='')as f:json.dump(value,f,indent=2);f.write('\n')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);sub=p.add_subparsers(dest='command',required=True)
    c=sub.add_parser('calibrate');c.add_argument('--design',type=Path,required=True);c.add_argument('--out',type=Path,required=True)
    c=sub.add_parser('compare');c.add_argument('mode',choices=MODES)
    for name in ('design','calibration','audit','phase-audit','out'):c.add_argument('--'+name,type=Path,required=True)
    for name in ('settled-result','landing-result'):c.add_argument('--'+name,type=Path)
    a=p.parse_args(argv)
    if a.command=='calibrate':calibrate_design(a.design,a.out);return 0
    return compare_design(a.mode,a.design,a.calibration,a.audit,a.phase_audit,a.settled_result,a.landing_result,a.out)


if __name__=='__main__':raise SystemExit(main())
