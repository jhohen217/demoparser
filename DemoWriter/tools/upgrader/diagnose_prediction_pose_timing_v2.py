"""Compare prediction branches without relabelling poses or changing seam gates."""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import statistics
import struct

from .numeric_report_io_v1 import document
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .inspect_recorded_aim_motion_v1 import angular_step,direction

LAGS=tuple(range(-3,4))


def chord(first,second,radius):
    angle=angular_step(direction(first['yaw'],first['pitch']),direction(second['yaw'],second['pitch']))
    return 2*radius*math.sin(math.radians(angle)/2)


def scores(rows,inputs,radius):
    boundary=[r['label_boundary']for r in rows if 'label_boundary'in r]
    if any(b['demo_label']!=r['demo_label']for r in rows if (b:=r.get('label_boundary'))is not None):
        raise ValueError('Recorded label-boundary metrics must belong to their containing sample')
    eye=[r for r in boundary if r.get('root_relative_max_bone')=='eye_target']
    covered=[r for r in eye if all(r['demo_label']-lag in inputs and r['previous_demo_label']-lag in inputs for lag in LAGS)]
    values={}
    for lag in LAGS:
        errors=[abs(r['root_relative_max_bone_step']-chord(inputs[r['previous_demo_label']-lag],inputs[r['demo_label']-lag],radius))for r in covered]
        ordered=sorted(errors)
        position=(len(ordered)-1)*.95
        p95=(ordered[math.floor(position)]*(1-(position%1))+ordered[math.ceil(position)]*(position%1))if ordered else None
        values[str(lag)]=dict(pairs=len(errors),mean_absolute_error=statistics.mean(errors)if errors else None,
            median_absolute_error=statistics.median(errors)if errors else None,maximum_absolute_error=max(errors)if errors else None,
            p95_absolute_error=p95)
    return dict(boundary_pairs=len(boundary),rows_without_boundary_metrics=len(rows)-len(boundary),
        other_maximum_bone_pairs=len(boundary)-len(eye),eye_maximum_pairs=len(eye),
        unavailable_common_source_pairs=len(eye)-len(covered),scores=values,
        coverage_rule='Identical pair set at every lag; require all fixed -3..3 source pairs. No measured-error selection.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--candidate-inputs',type=Path,required=True)
    p.add_argument('--genuine-inputs',type=Path,required=True);p.add_argument('--header-build',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    plan_ref,plan=document(a.plan);header_ref,header=document(a.header_build)
    io.require(header['envelope']['entity_and_animation_bits_exact'],'Header-only entity/recipe preservation proof required')
    curves={};curve_refs={};curve_sources={}
    for key,path in [('candidate',a.candidate_inputs),('genuine',a.genuine_inputs)]:
        ref,d=document(path);ar,old=document(d['audit']['path'])
        io.require(ar==d['audit']and d['producer']==io.pin(Path(__file__).with_name('inspect_recorded_aim_motion_v1.py')),
                   'Exact previously audited source-input producer required')
        io.require(pin_demo(old['candidate']['path'])==old['candidate'],'Original input-curve demo changed')
        curve_refs[key]=ref;curve_sources[key]=old['candidate']
        curves[key]={r['packet_label']:r for r in d['rows']}
        io.require(len(curves[key])==len(d['rows']),'Unique original source-input labels required')
    captures=[];radii=collections.defaultdict(list)
    for case in plan['cases']:
        path=Path(case['out'])/'result.json';ref,n=document(path)
        io.require(n['state']=='observations_collected'and not n['failures']and n['process_exit_code']==0 and
            all(n[k]for k in ('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed',
                            'adapter_sources_unchanged','fps_limit_controls_restored','demo_prediction_control_restored')),
            'Complete restored prediction observation required')
        io.require(n['reader']==plan['producers'][0]and all(io.pin(v['path'])==v for v in plan['producers']),
                   'Exact sealed current prediction capture sources required')
        key='genuine'if case['name'].startswith('genuine')else'candidate'
        expected=curve_sources[key]
        io.require(n['demo']==expected or key=='candidate'and n['demo']==header['candidate']and header['source']==expected,
                   'Native input must be the exact curve source or proved header-only variant')
        epochs_ref,epochs=document(str(Path(case['out']))+'.epochs.json')
        state_ref,state=document(str(Path(case['out']))+'.component-state.json')
        rows=[r for w in n['running_windows']for r in w['rows']]
        io.require(epochs['observation']==state['observation']==ref and state['recipe_epochs']==epochs_ref and
            len(rows)==epochs['accepted_frames']==epochs['unambiguous_resident_identity_frames']==state['matching_frames']and
            not state['mismatching_frames'],'Every accepted recipe and held-state sample must independently match')
        control=n['demo_prediction_control'];expected_mode=control['original']if case['mode']is None else case['mode']
        io.require(control['requested']==case['mode']and control['actual']==expected_mode and control['restored']and
            control['restored_value']==control['original'],'Requested/observed/restored console control required')
        for sample in n['samples']:
            for actor in sample['actors']:
                bone=actor['pawn'];names=bone['names'];records=bone['records']
                points=[records[names.index(s)][:3]for s in ('head_0','eye_target')]
                radius=math.dist(*points);radii[bone['bone_order_sha256']].append(radius)
        captures.append((case,ref,n,rows,key,dict(epochs=epochs_ref,component_state=state_ref)))
    result=[]
    for case,ref,n,rows,key,audits in captures:
        order={r['bone_order_sha256']for r in rows};io.require(len(order)==1,'One native bone ordering required')
        radius_values=radii[next(iter(order))];io.require(radius_values,'Direct paused head/eye geometry required')
        radius=statistics.median(radius_values);flags=collections.Counter();ticks=collections.Counter();modes=collections.Counter()
        clock_steps=collections.Counter()
        primitive_refs={json.dumps(r['graph_fields']['_simulation_time_primitive']['proof'],sort_keys=True)for r in rows}
        io.require(len(primitive_refs)==1,'One exact loaded primitive proof required')
        expected=json.loads(next(iter(primitive_refs)));tr,types=document(expected['path'])
        io.require(tr==expected and types['qualified']and types['owned_process_birth_filetime']==n['process_birth_filetime'],
                   'Loaded primitive proof must belong to the actual capture')
        health=next(r for r in types['fields']if r['field']=='m_iHealth')
        for r in rows:
            g=r['graph_fields'];pr=g['_demo_prediction_state'];f=g['_component_epoch_candidates']['fields']['pawn']
            st=f['m_nSimulationTick'];actual=struct.unpack('<i',bytes.fromhex(st['raw_hex']))[0]
            io.require(int(st['declaration']['loaded_type_word_hex'],16)==health['type_object']and actual==st['i32_candidate'],
                       'Actual simulation tick must share the independently loaded int32 type')
            io.require(pr['two_pass_equal']and pr['profile']==plan['profile']and pr['value_i32']==n['demo_prediction_control']['actual'],
                       'Every accepted sample must bind the actual prediction setting')
            modes[pr['value_i32']]+=1;flags[pr['named_predictable_flags']['pawn']]+=1;ticks[actual]+=1
            clock_steps[round(f['m_flSimulationTime']['f32_candidate']*64)-r['client_tick']]+=1
        result.append(dict(name=case['name'],native=ref,audits=audits,accepted_samples=len(rows),
            all_samples_recipe_and_identity_matched=True,registered_prediction_values=dict(modes),
            predictable_flag_counts=dict(flags),simulation_tick_counts=dict(ticks),
            simulation_time_minus_client_tick=dict(clock_steps),paused_errors=[s['errors']for s in n['samples']],
            eye_radius_measurements=radius_values,eye_radius_median=radius,
            chord_diagnostic=scores(rows,curves[key],radius)))
    report=dict(schema='prediction-branch-pose-timing-diagnostic.v2',producer=io.pin(__file__),plan=plan_ref,
        header_build=header_ref,source_input_curves=curve_refs,cases=result,
        findings=['The named predictable flag gates the current native network-recipe application branch.',
            'A negative simulation-tick sentinel in prediction-off playback is not by itself an invalid pose or missing required field.',
            'Compare reference and candidate with the actual prediction branch matched before freezing replacement seam limits.'],
        metric_source='Original nested label_boundary records; raw adjacent-render metrics remain unchanged in the native parent.',
        superseded_diagnostic='v1 used outer adjacent-render steps and is invalid for whole-tick chord scores. Native branch flags and raw captures are unaffected.',
        fixed_lags=list(LAGS),offset_applied=0,thresholds_changed=False,seam_qualified=False,
        bone_completion_timestamp_qualified=False,conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),cases=[dict(name=c['name'],samples=c['accepted_samples'],
        flags=c['predictable_flag_counts'],lags=c['chord_diagnostic']['scores'])for c in result])))
    return 0


if __name__=='__main__':raise SystemExit(main())
