"""Audit actual paired model-binding observations, including all refusals.

This does not establish visibility, draw submission, material/probe lighting,
complete renderer coverage, or animation fidelity.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo


def assess(native,entry):
    samples=[]
    for sample in native['samples']:
        census=sample.get('owned_model_inventory',{}).get('all_scene_binding_census')
        if census is None:
            samples.append(dict(requested_tick=sample['requested_tick'],census_present=False,passed=False,
                                error=sample.get('owned_model_inventory_error')))
            continue
        bindings=census['bindings'];models=census['models']
        missing=[];mismatches=[]
        for model in models:
            if not model['model_binding']:
                if model.get('model_name'):missing.append(model)
                continue
            binding=bindings[model['binding_key']]
            declared=model.get('model_name');resolved=binding.get('resolved_resource_name')
            if declared and resolved and declared.removesuffix('_c').lower()!=resolved.removesuffix('_c').lower():
                mismatches.append(dict(scene=model['scene'],owner=model['owner_entity'],declared_model=declared,
                                       resolved_resource=resolved,binding=binding['binding']))
        labels=sample['requested_tick']==sample['actual_paused_console_label']
        paired=sample.get('owner_inventory_two_pass_equal') is True and sample.get('console_label_stable') is True
        unresolved=[key for key,b in bindings.items() if not b['named_identity_qualified'] or not b.get('data_pointer')]
        invalid_bone_counts=[m['scene']for m in models if m['model_object'] and not 0<=m['model_bone_count']<=256]
        passed=bool(models and bindings and labels and paired and not any((census['refusals'],unresolved,
            census['anonymous_or_error_bindings'],census['explicit_error_names'],missing,mismatches,invalid_bone_counts)))
        samples.append(dict(requested_tick=sample['requested_tick'],actual_paused_label=sample['actual_paused_console_label'],
            census_present=True,paired_equal=paired,entity_records_examined=census['entity_records_examined'],
            base_entity_roots=len(census['base_entity_roots']),scenes_visited=census['scenes_visited'],
            model_scenes=len(models),unique_bindings=len(bindings),named_bindings=census['named_model_bindings'],
            unresolved_bindings=unresolved,anonymous_or_error_bindings=census['anonymous_or_error_bindings'],
            explicit_error_names=census['explicit_error_names'],named_unbound_scenes=missing,
            declared_resolved_name_mismatches=mismatches,invalid_model_bone_counts=invalid_bone_counts,
            refusal_count=len(census['refusals']),refusals=census['refusals'],passed=passed))
    session_ok=(native['state']=='observations_collected' and not native['failures'] and native['owned_process_closed']
        and native['process_exit_code']==0 and native['source_unchanged'] and native['runtime_unchanged']
        and native['alias_removed'] and native.get('fps_limit_controls_restored')
        and native.get('adapter_sources_unchanged') and native.get('shutdown_control_source_unchanged'))
    return dict(role=entry['role'],session_pass=session_ok,samples=samples,
        all_requested_labels_observed=[s['requested_tick']for s in samples]==entry['ticks'],
        passed=bool(session_ok and len(samples)==len(entry['ticks']) and
            [s['requested_tick']for s in samples]==entry['ticks'] and all(s['passed']for s in samples)))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--policy',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--control-only',action='store_true')
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase audit required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    pr,policy=io.document(args.policy)
    for ref in [*policy['runtime_inputs'].values(),*policy['sources'],policy['resource_profile']]:
        io.require(io.pin(ref['path'])==ref,'Pinned current census input changed')
    io.require(pin_demo(policy['candidate']['path'])==policy['candidate'],'Candidate changed')
    entries=[]
    for entry in policy['entries'][:1] if args.control_only else policy['entries']:
        ar,attempt=io.document(entry['output']+'.capture-attempt.json')
        nr,native=document(Path(entry['output'])/'result.json')
        io.require(attempt['policy']==pr and attempt['command']==entry['command'] and attempt['observation']==nr,
                   'Actual terminal attempt/result identity required')
        io.require(native['frames_saved']==native['process_memory_writes']==native['engine_function_calls']==0
                   and not native['dll_injection'] and native['runtime']==policy['runtime_inputs']['runtime'],
                   'Current numeric-only owned observation required')
        if entry['role']=='candidate':io.require(native['demo']==policy['candidate'],'Native candidate identity differs')
        launch=native['launch']
        io.require('-nosound' in launch and '-windowed' in launch and launch[launch.index('-h')+1]=='640',
                   'Muted640p window required')
        result=assess(native,entry)
        result.update(attempt=ar,native=nr,actual_child_exit_code=attempt['capture_python_exit_code'])
        result['passed']=result['passed'] and attempt['capture_python_exit_code']==0
        entries.append(result)
    io.require(io.pin(args.policy)==pr,'Policy changed')
    result=dict(schema='current-scene-binding-census-audit.2000947.v1',producer=io.pin(__file__),policy=pr,
        control_only=args.control_only,entries=entries,diagnostic_gate_pass=all(e['passed']for e in entries),
        renderer_visibility_qualified=False,material_and_lighting_qualified=False,native_pose_accuracy_qualified=False,
        all_demo_ticks_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),passed=result['diagnostic_gate_pass'],
                         roles=[dict(role=e['role'],passed=e['passed'])for e in entries])))


if __name__=='__main__':main()
