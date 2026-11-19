"""Cold-replay all130 references and full retained207/207/19 diagnostic scopes.

Correct only motion grouping after all native source-origin checks pass. The
old calibration must reproduce exactly. New group limits use unchanged math
and constants. Retained controls predate this seal and remain retrospective,
even if their numeric focus gates pass; fresh qualification is separate.
"""
import argparse
import collections
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v3 import document
from . import ground_context_seam_policy_v4 as old
from .current_toolset_v1 import Toolset
from .source_scene_origin_v1 import qualify_linear_channel
from .audit_sampled_root_motion_v1 import audit_loaded
from .sampled_motion_seam_dataset_v1 import recondition,TAG
from .ground_reference_ancestry_v1 import validate_focus,validate_window_labels
from .capture_equivalence_2000947_v2 import same_capture,check_capture
from .native_reference_binding_2000947_v1 import validate_reference


def save(path,value):
    with path.open('x',encoding='utf8',newline='')as f:json.dump(value,f,indent=2,allow_nan=False);f.write('\n')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','settled-comparison','landing-comparison','candidate-comparison','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--applied-domain',choices=('xyz','planar','setter-planar'),default='xyz')
    args=parser.parse_args(argv);fresh_directory(args.out);dr,design=old.design_at(args.design);cr,cal=io.document(args.calibration)
    io.require(cal['design']==dr and len(design['training'])==len(cal['references'])==68
        and sum(len(e['starts'])for e in design['training'])==130,'Exact complete frozen130-reference calibration required')
    comparisons={}
    for mode,path in(('settled-control',args.settled_comparison),('landing-control',args.landing_comparison),('candidate',args.candidate_comparison)):
        rr,value=document(path);io.require(value['design']==dr and value['calibration']==cr and value['mode']==mode,'Exact retained old comparison required')
        comparisons[mode]=(rr,value)
    auditor=audit_loaded
    if args.applied_domain=='planar':
        from .audit_sampled_planar_motion_v1 import audit_loaded as auditor
    if args.applied_domain=='setter-planar':
        from .audit_sampled_setter_motion_v1 import audit_loaded as auditor
    def admitted(result):
        if not result['source_origin_channel_qualified']:return False
        if args.applied_domain=='xyz':return True
        if args.applied_domain=='setter-planar':return result['source_motion_conditioning_qualified']
        return result['source_planar_motion_qualified']
    tools=Toolset();channel=qualify_linear_channel()
    if args.applied_domain=='setter-planar':
        from .audit_sampled_setter_motion_v1 import qualify_setter
        channel['origin_setter']=qualify_setter()
    args.out.mkdir()
    sources=[io.pin(Path(__file__).with_name(name))for name in('backtest_sampled_motion_scope_v1.py','sampled_motion_seam_dataset_v1.py','audit_sampled_root_motion_v1.py','source_scene_origin_v1.py')]
    if args.applied_domain in('planar','setter-planar'):sources.append(io.pin(Path(__file__).with_name('audit_sampled_planar_motion_v1.py')))
    if args.applied_domain=='setter-planar':sources.append(io.pin(Path(__file__).with_name('audit_sampled_setter_motion_v1.py')))
    policy=dict(schema='sampled-motion-full-scope-backtest-policy.v1',producer=io.pin(__file__),declared_at_unix_ns=time.time_ns(),
        original_design=dr,original_calibration=cr,retained_comparisons={k:v[0]for k,v in comparisons.items()},sources=sources,
        channel=channel,settings=design['calibration'],eligibility=design['eligibility'],motion_group_tag=TAG,
        source_choice='Original source-cell origins at actual independent scene sampler endpoints/fraction; direction relative to the after-sample source scene yaw.',
        applied_domain=args.applied_domain,
        origin_admission=('Every selected source snapshot and applicable interpolation cache must match XYZ bit-exact, including excluded/warmup samples. '+
            ('Physical XY must remain compatible with the installed native setter absolute floor; this is not exact applied translation or a replay of setter prior state.'if args.applied_domain=='setter-planar'else
             'Applied physical '+('XY'if args.applied_domain=='planar'else'XYZ')+' must also match bit-exact.')+
            ' Any failure of these declared channels refuses the complete run. All physical XYZ residuals remain explicit and unqualified; no residual is fitted or subtracted.'),
        original_all_four_metrics_exclusions_and_reference_ancestry_preserved=True,original_numeric_constants_unchanged=True,
        references=130,settled_focus_pairs=207,landing_focus_pairs=207,candidate_focus_pairs=19,
        all31_candidate_rows_required=True,old_required_source_groups=design['required_landing_control_groups'],
        retrospective_only=True,fresh_native_controls_still_required=True,conversion_qualified=False,promoted=False)
    save(args.out/'policy.json',policy);receipt_path=args.out/'execution.json'
    receipt=dict(schema='sampled-motion-full-scope-backtest-execution.v1',policy=io.pin(args.out/'policy.json'),state='running',references=[],controls=[],conversion_qualified=False)
    def persist():receipt_path.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8',newline='')
    legacy=[];corrected=[];partitions=[];capture_signature=None;coverage=collections.Counter();origin_reports=[]
    try:
        persist()
        for index,(entry,reference)in enumerate(zip(design['training'],cal['references'],strict=True)):
            ar,audit,native=old.load_entry(entry,design)
            io.require(ar==reference['audit']and audit['source_ground_proof']==reference['ground_context_proof'],'Frozen reference ground/source proof changed')
            if capture_signature is None:capture_signature=native
            else:same_capture(capture_signature,native)
            origin_ref,origins=auditor(ar,audit,native,entry['phase_audit'],args.out/f'training-{index:03d}.origins',tools,channel)
            io.require(admitted(origins),'Original-source declared origin channel failed; do not omit a reference')
            before=old.dataset.measured_rows(audit,design['eligibility'],entry['starts'],design['clock_policy'])
            after=recondition(before,audit,origins,design['eligibility'])
            for rows in(before,after):
                for row in rows:row['reference_audit']=ar
            legacy.extend(before);corrected.extend(after);coverage.update(origins['counts']);origin_reports.append(origin_ref)
            partitions.append(dict(observation_projection=native.get('observation_projection')))
            row=dict(index=index,audit=ar,phase=entry['phase_audit'],observation=audit['observation'],source=audit['source'],
                ground_history=entry['ground_history'],starts=entry['starts'],origin_audit=origin_ref,pairs=len(before))
            receipt['references'].append(row);persist();print('source origin reference checked',index+1,'/68',flush=True)
        old.dataset.complete_partitions(partitions)
        io.require(len(legacy)==len(corrected)==cal['total_boundary_pairs'],'Every original boundary pair required')
        groups=old.calibrate(legacy,design['calibration']);io.require(groups==cal['groups'],'Every original group count, limit and witness must cold-reproduce exactly')
        new_groups=old.calibrate(corrected,design['calibration']);domain=old.domain_coverage(new_groups)
        calibration=dict(schema='source-sampled-motion-diagnostic-calibration.v1',producer=io.pin(__file__),policy=receipt['policy'],
            original_design=dr,original_calibration=cr,references=receipt['references'],groups=new_groups,
            covered_pairs_by_ground_domain=domain,total_boundary_pairs=len(corrected),original_all_groups_exact=True,
            original_eligibility_exclusions_exact=True,original_numeric_constants_unchanged=True,
            source_origin_counts=dict(coverage),source_origin_reports=origin_reports,sealed_at_unix_ns=time.time_ns(),
            full_domain_coverage_floors_satisfied=all(domain.get(d,0)>=80 for d in old.dataset.REQUIRED_DOMAINS),
            fresh_controls_qualified=False,retrospective_only=True,conversion_qualified=False,promoted=False)
        save(args.out/'calibration.json',calibration);receipt['calibration']=io.pin(args.out/'calibration.json');persist()
        results={}
        for mode,(rr,prior)in comparisons.items():
            entry=design['candidate_capture']if mode=='candidate'else design['controls'][mode]
            ar,audit,native=old.dataset.load_audit(prior['audit']['path'],prior['phase_audit']['path'],entry['ground_history'],design['ground_context_profile'])
            validate_window_labels(native);check_capture(native,design['capture_wrappers']);same_capture(capture_signature,native)
            io.require(ar==prior['audit'],'Retained comparison motion parent changed')
            if mode=='candidate':starts=[428];spans=[entry['focus_labels']];required=entry['required_focus_pairs']
            else:
                starts=entry['starts'];spans=entry['focus_spans'];required=[]
                io.require(validate_reference(entry,ar,audit,native)is None and audit['source']==audit['candidate']==entry['reference_recording'],
                           'Distinct untouched genuine retained controls required')
                io.require(all(audit['source']['sha256']!=r['source']['sha256']for r in receipt['references']),'Control source cannot be a training source')
            validate_focus(mode,starts,spans,required)
            io.require([w['requested_tick']for w in native['running_windows']]==starts and
                all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows']),'Complete original control/candidate windows required')
            origin_ref,origins=auditor(ar,audit,native,prior['phase_audit'],args.out/(mode+'.origins'),tools,channel)
            io.require(admitted(origins),'Retained control/candidate declared origin channel failed')
            before=old.dataset.measured_rows(audit,design['eligibility'],starts,design['clock_policy'])
            io.require(len(before)==len(prior['rows'])and all(all(saved[k]==v for k,v in current.items())for current,saved in zip(before,prior['rows'],strict=True)),
                       'All original metrics, exclusions and group facts must reproduce the retained comparison')
            after=recondition(before,audit,origins,design['eligibility'])
            for row in after:
                row['classification']=old.classify(row,new_groups)
                if mode!='candidate'and row['group']is not None and row['source_ground_context']['domain']!=entry['expected_ground_domain']:
                    row['classification']='wrong_independent_source_ground_domain'
            result=dict(schema='source-sampled-motion-retrospective-comparison.v1',mode=mode,producer=io.pin(__file__),policy=receipt['policy'],
                calibration=receipt['calibration'],original_comparison=rr,origin_audit=origin_ref,audit=ar,phase=prior['phase_audit'],
                rows=after,focus_gate=old.focus_gate(after,spans,required),classifications=dict(collections.Counter(r['classification']for r in after)),
                old_all_metrics_and_exclusions_exact=True,numeric_constants_unchanged=True,original_starts=starts,original_focus_spans=spans,
                original_required_pairs=required,retrospective_only=True,freshness_requirement_met=False,
                independent_controls_qualified=False,conversion_qualified=False,promoted=False)
            save(args.out/(mode+'.comparison.json'),result);results[mode]=result
            receipt['controls'].append(dict(mode=mode,comparison=io.pin(args.out/(mode+'.comparison.json')),focus=result['focus_gate'],classifications=result['classifications']))
            persist();print('retrospective scope checked',mode,result['focus_gate'],flush=True)
        candidate=results['candidate'];focus=design['candidate_capture']['focus_labels']
        needed={r['group']for r in candidate['rows']if focus[0]<=r['demo_label']<=focus[1]and r['group']is not None}
        full_needed={r['group']for r in candidate['rows']if r['group']is not None}
        correspond={g:sorted({r['group']for r in candidate['rows']if r['resident_motion_group']==g})for g in design['required_landing_control_groups']}
        missing={g for g in full_needed if g not in new_groups or not new_groups[g]['covered']}
        landing=results['landing-control'];spans=design['controls']['landing-control']['focus_spans']
        controls_missing=old.missing_control_groups(landing['rows'],spans,needed)
        summary=dict(schema='source-sampled-motion-full-scope-retrospective-summary.v1',producer=io.pin(__file__),policy=receipt['policy'],
            calibration=receipt['calibration'],all130_references_checked=True,all_original_groups_and_numeric_constants_preserved=True,
            original_scope_shapes_preserved=True,source_origin_counts=dict(coverage),
            retrospective_results=receipt['controls'],focus_source_groups=sorted(needed),full_candidate_source_groups=sorted(full_needed),
            full_candidate_source_groups_uncovered=sorted(missing),old_source_requirement_correspondence=correspond,
            old_source_requirements_without_a_current_correspondence=sorted(g for g,v in correspond.items()if not v),
            corrected_landing_control_focus_source_groups_missing=controls_missing,
            freshness_requirement_met=False,fresh_native_controls_and_candidate_still_required=True,
            corrected_axis_source_coverage_qualified=False,retrospective_only=True,conversion_qualified=False,promoted=False)
        summary.update(applied_domain=args.applied_domain,physical_xyz_presentation_qualified=False,physical_xyz_residuals_preserved=True)
        save(args.out/'summary.json',summary);receipt.update(state='complete_retrospective_diagnostic',summary=io.pin(args.out/'summary.json'));persist()
        io.require(io.pin(args.design)==dr and io.pin(args.calibration)==cr,'Historical design/calibration changed')
        old.dataset.check_dependencies(design['dataset_dependencies']);tools.check_unchanged()
        print(json.dumps(dict(summary=receipt['summary'],reference_windows=130,domain=domain,retrospective_only=True)))
    except BaseException as error:
        receipt.update(state='failed',error=str(error));persist();raise


if __name__=='__main__':main()
