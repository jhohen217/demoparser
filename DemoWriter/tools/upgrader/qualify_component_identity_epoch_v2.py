"""Validate a predeclared, typed per-component identity timing experiment.

This gate is scoped to its explicit recordings/windows and installed build.
It does not qualify cached-bone timestamps, renderer phase or a full converter.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .audit_component_state_epochs_v1 import tick_candidate
from .current_capture_2000939.qualify_simulation_primitive_types_2000946_v1 import validate_types


def precise_tick(field,interval):
    io.require(type(interval)in(int,float)and math.isfinite(interval)and interval>0,'Positive finite recorded interval required')
    bits=int.from_bytes(bytes.fromhex(field['raw_hex']),'little');exponent=(bits>>23)&255
    io.require(exponent<255,'Finite float32 component value required')
    spacing=2.**(exponent-127-23)if exponent else 2.**-149
    io.require(spacing*.5/interval<=1/16,'Float32 epoch uncertainty exceeds1/16recorded tick')
    return tick_candidate(field,interval)


def window_coverage(windows,entry,requirements):
    io.require([w['requested_tick']for w in windows]==entry['starts'],'Every planned native window required')
    io.require(len(windows)==len(entry['focus_spans']),'One exact focus span per native window required')
    output=[]
    for window,span in zip(windows,entry['focus_spans']):
        rows=window['rows'];labels={r['demo_label']for r in rows};required=set(range(span[0],span[1]+1))
        io.require(len(rows)>=requirements['minimum_frames_per_window']and required<=labels,
                   'Full planned focus-label coverage required')
        output.append(dict(start=window['requested_tick'],accepted_frames=len(rows),focus_span=span,
            required_labels=len(required),observed_required_labels=len(required&labels),missing_labels=[]))
    io.require(len(output)==len(entry['focus_spans']),'One exact focus span per native window required')
    return output


def normal_preroll(native,design,entry):
    io.require(native['producer']==design['capture_host']and native['observer_preroll_ticks']==2 and
        native['seek_timescale']==design['preroll_rate']==.125,'Fixed normal-step collector required')
    io.require([s['requested_tick']for s in native['samples']]==entry['starts'],'Every exact requested paused label required')
    result=[]
    for sample,target in zip(native['samples'],entry['starts']):
        witness=sample['observer_preroll_witness']
        io.require(sample['actual_paused_console_label']==target and witness['kind']=='normal_demo_step_tick_preroll.2000946.v1'and
            witness['producer']==design['normal_step']and witness['start_label']==target-2 and witness['target_label']==target and
            witness['step_ticks']==2 and witness['rate']==.125 and witness['observed_labels']==[target-2,target-1,target]and
            witness['console_end_labels']==[str(target)]and witness['ending_pause_verified']and
            not witness['fast_seek_issued']and not witness['measurement_label_changed'],'Normal playback must initialize the unchanged target')
        result.append(dict(target=target,source=witness['producer'],observed_labels=witness['observed_labels'],measurement_label_changed=False))
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('mode',choices=('independent-control','candidate'))
    for key in('design','observation','recipe-epochs','component-state','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--control-result',type=Path);a=p.parse_args(argv)
    dr,design=io.document(a.design)
    io.require(design['schema']=='component-identity-validation-design.2000946.v2','Frozen explicit identity validation design required')
    nr,native=document(a.observation);er,epochs=io.document(a.recipe_epochs);sr,states=io.document(a.component_state)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase qualification required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));entry=design['independent_control'if a.mode=='independent-control'else'candidate']
    io.require(nr['path']==entry['observation']and er['path']==entry['recipe_epochs']and sr['path']==entry['component_state'],
               'Exact predeclared observation and audit destinations required')
    io.require(native['demo']==entry['demo']and pin_demo(entry['demo']['path'])==entry['demo'],
               'Exact predeclared DEM required')
    io.require(native['state']=='observations_collected'and not native['failures']and native['process_exit_code']==0 and
        all(native[k]for k in('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed','fps_limit_controls_restored','adapter_sources_unchanged')),
        'Successful fully restored owned native capture required')
    io.require((native['process_birth_filetime']-116444736000000000)*100>design['sealed_at_unix_ns'],
               'Native validation process must start after the frozen design')
    io.require(native['reader']==design['capture_wrapper']and design['capture_wrapper']in native['adapter_sources']and
        native['fps_limit']==design['fps_limit']and all(w['timescale']==design['timescale']for w in native['running_windows']),
        'Planned typed wrapper and sampling conditions required')
    io.require(all(not native[k]for k in('frames_saved','dll_injection','process_memory_writes','engine_function_calls')),
               'Numeric-only read-only native observations required')
    preroll=normal_preroll(native,design,entry)
    coverage=window_coverage(native['running_windows'],entry,design['requirements'])
    rows=[r for w in native['running_windows']for r in w['rows']]
    io.require(epochs['observation']==states['observation']==nr and states['recipe_epochs']==er and
        epochs['source']==states['source']==entry['demo']and epochs['accepted_frames']==states['accepted_frames']==len(rows),
        'Complete same-observation source audits required')
    io.require(epochs['producer']==design['recipe_auditor']and states['producer']==design['component_auditor']and
        states['mismatching_frames']==0 and states['matching_frames']==len(rows)and
        not states['offset_fitted']and not epochs['offset_fitted'],'Fixed producers,zero fitted offsets and zero component identity mismatches required')
    proof_refs={json.dumps(r['graph_fields']['_simulation_time_primitive']['proof'],sort_keys=True)for r in rows}
    io.require(len(proof_refs)==1,'One exact owned-process primitive type proof required')
    expected=json.loads(next(iter(proof_refs)));tr,types=io.document(expected['path'])
    io.require(tr==expected and types['qualified']and types['producer_unchanged']and
        types['producer']==design['type_inspector']and types['owned_process_birth_filetime']==native['process_birth_filetime']and
        types['client']==native['modules']['client.dll'],'Type proof must belong to the actual validation process')
    validate_types(types['fields'])
    for field in types['fields']:
        mod=field['owner_module'];pin={k:mod[k]for k in('path','bytes','sha256')}
        io.require(pin==design['schema_module']and io.pin(pin['path'])==pin,'Frozen installed schema module required')
    for raw,epoch,state in zip(rows,epochs['rows'],states['rows']):
        binding=raw['graph_fields']['_simulation_time_primitive'];info=raw['graph_fields']['_component_epoch_candidates']
        io.require(binding['primitive_representation_qualified']and binding['type_name']=='float32'and
            binding['read_width_bytes']==4 and binding['proof']==tr and info['full_outer_bracket_equal'],
            'Coherent typed component observations required')
        io.require(len(epoch['matched_packet_labels'])==1 and epoch['matched_packet_labels']==[raw['demo_label']]and
            epoch['offset_applied']==0 and raw['demo_label']==state['demo_label']and raw['client_tick']==epoch['client_tick'],
            'Exact body recipe provenance without label shifts required')
        pt=precise_tick(info['fields']['pawn']['m_flSimulationTime'],states['declared_server_interval'])
        wt=precise_tick(info['fields']['weapon']['m_flSimulationTime'],states['declared_server_interval'])
        io.require(pt==wt==state['pawn_simulation_tick_candidate']==state['weapon_simulation_tick_candidate']and
            state['source_component_identity_matches']and state['native_active_wire_handle']==raw['active_weapon_wire_handle'],
            'Precise equal pawn/weapon simulation epochs and source held identity required')
    control_ref=None;switch_counts=[]
    if a.mode=='independent-control':
        io.require(all((entry['demo']['bytes'],entry['demo']['sha256'])!=(r['bytes'],r['sha256'])for r in design['training_recordings']),
                   'Independent recording must differ from every training recording')
        lr,timeline=io.document(entry['timeline']['path']);io.require(lr==entry['timeline']and timeline['source']==entry['demo'],
                   'Exact untouched independent recorded timeline required')
        io.require(len(timeline['windows'])==len(entry['focus_spans']),'All independent cases required')
        for span,window in zip(entry['focus_spans'],timeline['windows']):
            previous=None;changes=[]
            for row in window['rows']:
                if previous is not None and row['active_wire_handle']!=previous and span[0]<=row['tick']<=span[1]:changes.append(row['tick'])
                previous=row['active_wire_handle']
            io.require(len(changes)>=design['requirements']['minimum_source_switches_per_control_window'],
                       'Each independent focus must contain the planned real switches')
            switch_counts.append(dict(case=window['case'],repeat=window['repeat'],switch_ticks=changes))
    else:
        io.require(a.control_result is not None,'Independent-control qualification required first')
        control_ref,control=io.document(a.control_result)
        io.require(control['mode']=='independent-control'and control['design']==dr and control['scoped_identity_timing_passed'],
                   'Exact frozen independent-control pass required')
    io.require(all(io.pin(r['path'])==r for r in(dr,nr,er,sr,tr)),'Validation inputs changed')
    for key in('capture_wrapper','capture_host','normal_step','type_inspector','recipe_auditor','component_auditor','qualifier'):
        io.require(io.pin(design[key]['path'])==design[key],'Frozen validation producer changed: '+key)
    result=dict(schema='scoped-component-identity-validation.2000946.v2',producer=io.pin(__file__),mode=a.mode,
        design=dr,observation=nr,recipe_epochs=er,component_state=sr,primitive_type_proof=tr,
        independent_control_result=control_ref,scoped_identity_timing_passed=True,accepted_frames=len(rows),
        exact_recipe_frames=len(rows),typed_component_identity_frames=len(rows),component_identity_mismatches=0,
        coverage=coverage,normal_preroll=preroll,real_source_switches=switch_counts,offset_fitted=False,
        scope='Only the explicit stationary SAS/CT-knife/AK recordings and old r22 window on the pinned2000946installation. Separate body-recipe packet and live entity epochs;no global timestamp replacement.',
        production_join_qualified=False,bone_evaluation_timestamp_qualified=False,renderer_qualified=False,
        converter_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),mode=a.mode,frames=len(rows),scoped_identity_timing_passed=True)))
    return 0


if __name__=='__main__':raise SystemExit(main())
