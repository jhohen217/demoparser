"""Compare a declared source revision with the unchanged sealed ground policy.

Cold-recompute every original reference and both full207controls. Keep the
original19pairs, plus a separately captured earlier entry. An entry outside
the calibrated ground domains remains unqualified; it is never waived.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from . import ground_context_seam_policy_v4 as policy
from .numeric_report_io_v3 import document


def classified(audit, design, calibration, starts, *, expected_domain=None):
    rows=policy.dataset.measured_rows(audit,design['eligibility'],starts,design['clock_policy'])
    for row in rows:
        row['classification']=policy.classify(row,calibration['groups'])
        if expected_domain is not None and row['group'] is not None and row['source_ground_context']['domain']!=expected_domain:
            row['classification']='wrong_independent_source_ground_domain'
    return rows


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('revision','audit','phase-audit','entry-audit','entry-phase-audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);rr,revision=io.document(args.revision)
    io.require(revision['schema']=='ground-context-source-revision-plan.v1'
        and revision['comparer']==io.pin(__file__),'Exact predeclared source revision required')
    dr,design=policy.design_at(revision['design']['path'])
    cr,cal=io.document(revision['calibration']['path']);br,build=io.document(revision['construction']['path'])
    io.require((dr,cr,br)==tuple(revision[k]for k in ('design','calibration','construction'))
        and cal['design']==dr and cal['producer']==io.pin(Path(policy.__file__))
        and cal['dataset_dependencies']==design['dataset_dependencies']
        and build['source']==design['candidate'] and build['candidate']==revision['candidate']
        and build['rows']==22 and build['interval']==[428,449]
        and build['checks']['all_target_bytes_slots_topologies_resident_verified'],
        'Exact unchanged calibration and audited22-row source revision required')
    old_ref,old=document(revision['original_failed_result']['path'])
    io.require(old_ref==revision['original_failed_result'] and old['design']==dr
        and old['calibration']==cr and old['focus_gate']['within_envelope']==17
        and old['focus_gate']['not_passed_pairs']==[[436,437],[446,447]],'Preserved original candidate failure required')
    datasets=[];natives=[]
    for name,audit_path,phase_path in (('primary',args.audit,args.phase_audit),
                                     ('earlier_entry',args.entry_audit,args.entry_phase_audit)):
        spec=revision['captures'][name]
        ar,audit,native=policy.dataset.load_audit(audit_path,phase_path,
            design['candidate_capture']['ground_history'],design['ground_context_profile'])
        policy.validate_window_labels(native);policy.check_capture(native,design['capture_wrappers'])
        io.require(audit['candidate']==revision['candidate'] and audit['observation']['path']==spec['observation']
            and [w['requested_tick']for w in native['running_windows']]==[spec['start']]
            and all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows'])
            and (native['process_birth_filetime']-116444736000000000)*100>revision['prepared_at_unix_ns']>cal['sealed_at_unix_ns'],
            'Complete predeclared fresh native revision capture required')
        rows=classified(audit,design,cal,[spec['start']])
        if name=='primary':
            io.require(spec['start']==design['candidate_capture']['candidate_start']
                and spec['focus']==design['candidate_capture']['focus_labels']
                and spec['required_pairs']==design['candidate_capture']['required_focus_pairs'],
                'Original19pair scope and every critical pair must remain exact')
        else:
            io.require(spec['start']==420 and spec['focus']==[428,429]
                and spec['required_pairs']==build['required_new_entry_pairs']==[[427,428],[428,429]],
                'Earlier insertion requires both additional continuous entry pairs')
        gate=policy.focus_gate(rows,[spec['focus']],spec['required_pairs'])
        datasets.append(dict(name=name,audit=ar,phase_audit=audit['source_phase_proof'],rows=rows,focus_gate=gate))
        natives.append(native)
    policy.same_capture(*natives)
    for entry,reference in zip(design['training'],cal['references']):
        ar,audit,native=policy.load_entry(entry,design)
        io.require(ar==reference['audit'] and audit['source_ground_proof']==reference['ground_context_proof'],
                   'Every frozen reference must cold-recompute unchanged')
        policy.same_capture(native,natives[0])
    io.require(len(design['training'])==len(cal['references']),'Full120reference ancestry required')
    controls=[]
    for name in ('settled-control','landing-control'):
        control_ref,control=document(revision['controls'][name]['path']);entry=design['controls'][name]
        io.require(control_ref==revision['controls'][name] and control['mode']==name and
            control['design']==dr and control['calibration']==cr and control['focus_gate']['passed'],
            'Both original complete207control passes required')
        ar,audit,native=policy.dataset.load_audit(control['audit']['path'],control['phase_audit']['path'],
                                                entry['ground_history'],design['ground_context_profile'])
        io.require(ar==control['audit'] and policy.validate_reference(entry,ar,audit,native)is None,
                   'Exact genuinely independent control source required')
        policy.check_capture(native,design['capture_wrappers']);policy.same_capture(native,natives[0])
        rows=classified(audit,design,cal,entry['starts'],expected_domain=entry['expected_ground_domain'])
        gate=policy.focus_gate(rows,entry['focus_spans'],[])
        if name=='landing-control':
            missing=policy.missing_control_groups(rows,entry['focus_spans'],design['required_landing_control_groups'])
            gate['required_source_context_groups_missing']=missing;gate['passed']=gate['passed']and not missing
        io.require(rows==control['rows'] and gate==control['focus_gate'],'Every original control row and full207pass must reproduce')
        controls.append(control_ref)
    result=dict(schema='ground-context-source-revision-result.v1',producer=io.pin(__file__),revision=rr,
        design=dr,calibration=cr,construction=br,original_failed_result=old_ref,controls=controls,datasets=datasets,
        original19_gate=datasets[0]['focus_gate'],additional_entry_gate=datasets[1]['focus_gate'],
        all_required_gates_passed=all(d['focus_gate']['passed']for d in datasets),
        thresholds_changed=False,conditioning_changed=False,reference_scope_reduced=False,
        original_failure_replaced=False,source_pose_accuracy_qualified=False,conversion_qualified=False,promoted=False)
    policy.dataset.check_dependencies(design['dataset_dependencies'])
    policy.write(args.out,result)
    print(json.dumps(dict(report=io.pin(args.out),original19_gate=result['original19_gate'],
                         additional_entry_gate=result['additional_entry_gate'])))
    return 0 if result['all_required_gates_passed']else 1


if __name__=='__main__':raise SystemExit(main())
