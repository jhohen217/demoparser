"""Inspect one declared genuine batch against the unchanged130-window gate.

This is an applicability test. It neither adds samples to calibration nor
reclassifies the candidate, and the other declared batches remain pending.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from . import ground_context_seam_policy_v4 as old
from .capture_equivalence_2000947_v2 import check_capture,same_capture
from .ground_reference_ancestry_v1 import validate_window_labels
from .current_toolset_v1 import Toolset
from .source_scene_origin_v1 import qualify_linear_channel
from .audit_sampled_setter_motion_v1 import audit_loaded,qualify_setter
from .sampled_motion_seam_dataset_v1 import recondition


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('schedule','ground-history','calibration','out'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--batch',type=int,choices=range(9),required=True)
    args=parser.parse_args(argv);sr,schedule=io.document(args.schedule);cr,cal=document(args.calibration)
    dr,design=old.design_at(schedule['original_design']['path']);io.require(dr==schedule['original_design']==cal['original_design'],'Exact unchanged130 design required')
    batch=schedule['batches'][args.batch];prefix=Path(batch['out']);receipt_ref,receipt=io.document(Path(str(prefix)+'.audit-result.json'))
    io.require(receipt['state']=='complete_diagnostic_checked'and receipt['all_requested_labels_present']and
        receipt['plan']==batch['plan'],'Complete seven-stage batch audit required')
    ground_ref=io.pin(args.ground_history)
    ar,audit,native=old.dataset.load_audit(Path(str(prefix)+'.motion.json'),Path(str(prefix)+'.phase.json'),ground_ref,design['ground_context_profile'])
    io.require(audit['source']==audit['candidate']==schedule['source'],'Untouched genuine source recording required')
    validate_window_labels(native);check_capture(native,design['capture_wrappers'])
    baseline_ref,baseline=document(cal['references'][0]['observation']['path']);io.require(baseline_ref==cal['references'][0]['observation'],'Frozen reference observation changed');same_capture(baseline,native)
    starts=[r['start']for r in batch['selected']]
    io.require([w['requested_tick']for w in native['running_windows']]==starts and
        all(len(w['rows'])>=schedule['minimum_samples_per_window']for w in native['running_windows']),'All declared windows and64sample floor required')
    channel=qualify_linear_channel();channel['origin_setter']=qualify_setter()
    origin_ref,origins=audit_loaded(ar,audit,native,receipt['reports']['phase'],prefix.with_name(prefix.name+'.origins'),Toolset(),channel)
    io.require(origins['source_motion_conditioning_qualified'],'Every exact source/cache and native-floor comparison required')
    before=old.dataset.measured_rows(audit,design['eligibility'],starts,design['clock_policy']);rows=recondition(before,audit,origins,design['eligibility'])
    for row in rows:row['classification']=old.classify(row,cal['groups'])
    match={}
    for row in rows:
        if row['group']is None:continue
        group=match.setdefault(row['group'],dict(pairs=0,maximum_joint_step=0.,maximum_joint_step_witness=None))
        group['pairs']+=1;step=row['observer_time']['observer_time_metrics']['root_relative_max_joint_step_per_observer_tick']
        if step>group['maximum_joint_step']:group.update(maximum_joint_step=step,maximum_joint_step_witness=[row['previous_demo_label'],row['demo_label']])
    io.require(len(rows)==31*len(starts),'Every full native window pair required')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase applicability report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(sr,cr,dr,ground_ref,receipt_ref):io.require(io.pin(ref['path'])==ref,'Diagnostic batch parent changed')
    result=dict(schema='braking-native-corrected-clock-applicability.v1',producer=io.pin(__file__),schedule=sr,batch=args.batch,
        source=schedule['source'],audit=ar,phase=receipt['reports']['phase'],observation=audit['observation'],complete_history_audit=receipt_ref,
        ground_history=ground_ref,origin_audit=origin_ref,original_design=dr,unchanged_calibration=cr,starts=starts,rows=rows,
        classifications=dict(collections.Counter(r['classification']for r in rows)),groups=match,all32labels_and64samples_per_window=True,
        existing130references_preserved=True,candidate_changed=False,thresholds_changed=False,calibration_admission=False,
        full18window_schedule_complete=False,fresh_independent_controls_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),starts=starts,classifications=result['classifications'],group_summaries=match)))


if __name__=='__main__':main()
