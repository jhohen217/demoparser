"""Test a predeclared candidate revision against unchanged qualified limits.

The original failed gate is preserved. The original independent control is
revalidated; capture settings, conditioning, focus and limits cannot change.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v1 import load_audit, measured_rows
from .compare_component_observer_seams_v1 import classify, focus_gate
from .native_label_seam_screen_v1 import same_capture, validate_reference


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('revision','audit','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    pr,plan=io.document(args.revision)
    io.require(set(plan)=={'schema','design','calibration','independent_control','construction',
        'candidate','observation','prepared_at_unix_ns','comparer'} and
        plan['schema']=='component-seam-candidate-revision.v1' and plan['comparer']==io.pin(__file__),
        'Predeclared candidate revision without policy overrides required')
    dr,design=io.document(plan['design']['path']);cr,cal=io.document(plan['calibration']['path'])
    ir,control=io.document(plan['independent_control']['path']);br,build=io.document(plan['construction']['path'])
    io.require((dr,cr,ir,br)==tuple(plan[k] for k in ('design','calibration','independent_control','construction'))
        and cal['design']==dr and build['source']==design['candidate'] and build['candidate']==plan['candidate'],
        'Exact frozen policy,control and source-derived revision required')
    io.require(cal['producer']==design['calibrator'] and cal['dataset_producer']==design['dataset'] and
        cal['metric_producer']==design['metrics'] and cal['clock_policy']==design['clock_policy'] and
        all(io.pin(r['path'])==r for r in (cal['producer'],design['dataset'],design['metrics'])),
        'Frozen numerical policy or implementation changed')
    io.require(control['mode']=='independent-control' and control['design']==dr and control['calibration']==cr
        and control['focus_gate']['passed'] and control['producer']==io.pin(
            Path(__file__).with_name('compare_component_observer_seams_v1.py')),
        'Original independently qualified control required')
    ar,audit,native=load_audit(args.audit)
    io.require(audit['candidate']==plan['candidate'] and audit['observation']['path']==plan['observation'],
        'Exact new candidate and predeclared observation required')
    born=(native['process_birth_filetime']-116444736000000000)*100
    io.require(type(plan['prepared_at_unix_ns']) is int and
        born>plan['prepared_at_unix_ns']>cal['sealed_at_unix_ns'], 'Revision must precede actual native process birth')
    for entry,ref in zip(design['training'],cal['references']):
        rr,reference,observation=load_audit(Path(entry['audit']['path']))
        io.require(rr==entry['audit']==ref['audit'] and
            validate_reference(entry,rr,reference,observation)==ref['qualification'], 'Frozen training changed')
        same_capture(observation,native)
    io.require(len(design['training'])==len(cal['references'])>0 and
        native['reader']==design['capture_wrapper'] and native['adapter_sources'].count(design['capture_wrapper'])==1,
        'Complete unchanged calibration and capture family required')
    er,independent,ind_native=load_audit(Path(control['audit']['path']))
    io.require(er==control['audit'], 'Independent raw audit changed');same_capture(ind_native,native)
    entry=design['independent_control']
    independent_rows=measured_rows(independent,design['eligibility'],entry['starts'],design['clock_policy'])
    for row in independent_rows:row['classification']=classify(row,cal['groups'])
    io.require(independent_rows==control['rows'] and focus_gate(independent_rows,entry['focus_spans'])==control['focus_gate'],
        'Independent control no longer reproduces its complete pass')
    capture=design['candidate_capture']
    io.require([w['requested_tick'] for w in native['running_windows']]==[capture['candidate_start']] and
        all(w['timescale']==capture['run_timescale'] and len(w['rows'])>=design['minimum_frames_per_window']
            for w in native['running_windows']), 'Original playback window and minimum coverage required')
    rows=measured_rows(audit,design['eligibility'],[capture['candidate_start']],design['clock_policy'])
    for row in rows:row['classification']=classify(row,cal['groups'])
    gate=focus_gate(rows,[capture['focus_labels']],capture['required_focus_pairs'])
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='component-seam-candidate-revision-result.v1',producer=io.pin(__file__),revision=pr,
        audit=ar,candidate=plan['candidate'],design=dr,calibration=cr,independent_control=ir,construction=br,
        rows=rows,focus_gate=gate,classifications=dict(collections.Counter(r['classification'] for r in rows)),
        original_failure_replaced=False,thresholds_changed=False,conditioning_changed=False,
        source_pose_accuracy_qualified=False,bone_evaluation_time_qualified=False,renderer_qualified=False,
        conversion_qualified=False,promoted=False)
    io.require(all(io.pin(r['path'])==r for r in (pr,ar,dr,cr,ir,br)), 'Revision inputs changed')
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),focus_gate=gate)))
    return 0 if gate['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
