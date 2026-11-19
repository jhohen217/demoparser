"""Test a frozen flat-ground envelope on preselected genuine landing controls.

This is a reference-domain diagnostic. It preserves the207/19gate results,
every raw metric, the full two-window scope and the original classifications.
It cannot qualify a reference, candidate, new calibration or converter.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v10 import load_audit,measured_rows,check_dependencies
from .source_sampled_validation_plan_v2 import validate_window_labels
from .capture_equivalence_2000947_v2 import same_capture,check_capture
from .compare_component_observer_seams_v8 import classify


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('design','calibration','audit','phase-audit','selection','out'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);dr,design=io.document(a.design);cr,cal=io.document(a.calibration)
    sr,selection=io.document(a.selection)
    io.require(cal['design']==dr and cal['dataset_dependencies']==design['dataset_dependencies'],'Exact unchanged sealed calibration required')
    check_dependencies(design['dataset_dependencies'])
    io.require(selection['schema']=='landing-draw-source-only-selection.v1'and selection['source_only']and
        not selection['native_bones_used']and len(selection['selected'])==2,'Preselected two-window source-only diagnostic required')
    ar,audit,native=load_audit(a.audit,a.phase_audit);validate_window_labels(native)
    io.require(audit['source']==audit['candidate']==selection['source']and native['recording_provenance']['kind']=='genuine',
               'Unmodified genuine current-build source required')
    starts=[w['start']for w in selection['selected']]
    io.require([w['requested_tick']for w in native['running_windows']]==starts and
        all(len(w['rows'])>=design['minimum_frames_per_window']for w in native['running_windows']),
        'Complete predeclared windows and accepted frame coverage required')
    check_capture(native,design['capture_wrappers'])
    _,_,reference=load_audit(design['training'][0]['audit']['path'],design['training'][0]['phase_audit']['path'])
    same_capture(reference,native)
    rows=measured_rows(audit,design['eligibility'],starts,design['clock_policy'])
    focus=[]
    for row in rows:
        row['classification']=classify(row,cal['groups'])
        if any(w['focus_span'][0]<=row['demo_label']<=w['focus_span'][1]for w in selection['selected']):
            focus.append(row)
    io.require(len(focus)==46,'Every one of the46predeclared diagnostic focus pairs required')
    outside=[]
    for row in focus:
        if row['classification']!='outside_observer_time_envelope':continue
        rules=cal['groups'][row['group']]['metric_limits']
        violations=[dict(metric=name,actual=value,limit=rules[name]['limit'],ratio=value/rules[name]['limit'])
            for name,value in row['observer_time']['observer_time_metrics'].items()if value>rules[name]['limit']]
        outside.append(dict(pair=[row['previous_demo_label'],row['demo_label']],group=row['group'],
            violations=violations,maximum_bones=dict(all=row['metrics']['root_relative_max_bone'],joint=row['metrics']['root_relative_max_joint'])))
    result=dict(schema='genuine-landing-flat-reference-diagnostic.v1',producer=io.pin(__file__),
        design=dr,calibration=cr,selection=sr,audit=ar,phase_audit=audit['source_phase_proof'],
        accepted_native_samples=audit['accepted_frames'],all_window_labels_present=True,
        measured_boundary_pairs=len(rows),diagnostic_focus_pairs=len(focus),rows=rows,
        focus_classifications=dict(collections.Counter(row['classification']for row in focus)),outside_pairs=outside,
        genuine_current_engine_output_rejected_in_covered_groups=bool(outside),
        calibration_changed=False,group_conditioning_changed=False,rows_filtered=False,
        independent_gate_passed=False,candidate_gate_passed=False,new_reference_qualified=False,
        conversion_qualified=False,promoted=False,
        limitation='A genuine landing outside the flat reference demonstrates missing domain coverage for this diagnostic. It does not establish original C1 pose accuracy,explain every failed metric or override the retained failed19-pair result.')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase diagnostic result required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    io.require(io.pin(a.design)==dr and io.pin(a.calibration)==cr and io.pin(a.selection)==sr,'Frozen diagnostic inputs changed')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),focus_classifications=result['focus_classifications'],outside_pairs=outside)))


if __name__=='__main__':main()
