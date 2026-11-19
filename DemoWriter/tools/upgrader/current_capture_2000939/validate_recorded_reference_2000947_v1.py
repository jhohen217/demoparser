"""Admit historical genuine or explicitly model-derived playback references.

Admission permits current numeric observation. It never declares the derived
file genuine, native-compatible, calibrated or qualified for conversion.
"""
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..demo_file_io_v1 import pin_demo
from ..derive_agent_control_v2 import model_schedule
from ..prove_shared_agent_assets_v1 import PHOENIX,BALKAN
from tools.source2_resource_id import resource_id


def genuine(control):
    io.require(control['schema']in('native-weapon-idle-control.2000945.v1','native-weapon-idle-control.2000946.v1','native-weapon-idle-control.2000947.v1')and
        control['state']=='observations_collected'and control['owned_process_closed']and
        control['process_exit_code']==0 and control['runtime_unchanged']and control['recorded_demo'],
        'Closed successful historical genuine control required')
    demo=control['recorded_demo'];io.require(pin_demo(demo['path'])==demo,'Historical control changed')
    local=control['local_player'];pawn,handle=local['pawn_index'],local['pawn_wire_handle']
    io.require(type(pawn)is int and 0<pawn<0x4000 and type(handle)is int and handle&0x3fff==pawn,
        'Exact recorded local pawn generation required')
    return demo,{pawn:handle}


def validate(control,reference):
    if control['schema']in('native-weapon-idle-control.2000945.v1','native-weapon-idle-control.2000946.v1','native-weapon-idle-control.2000947.v1'):
        demo,actors=genuine(control)
        return dict(kind='genuine',demo=demo,actors=actors,recording_build=int(control['schema'].split('.')[1]))
    if control['schema']=='model-only-derived-agent-control.v1':
        from .validate_recorded_reference_2000946_v1 import validate as previous
        return previous(control,reference)
    io.require(control['schema']=='model-only-derived-agent-control.v2'and
        control['reference_kind']=='derived_model_only'and control['status']=='MODEL_ONLY_DERIVED'and
        control['model_only_change_verified']and control['all_animation_and_input_field_bits_preserved']and
        control['all_event_and_packet_timing_preserved'],'Explicit fully conserved model-only derivation required')
    parent_ref,parent=io.document(control['parent_control']['path'])
    io.require(parent_ref==control['parent_control'],'Genuine parent receipt changed')
    source,actors=genuine(parent)
    io.require(source==control['source']and parent['local_player']==control['local_player'],
        'Derived reference source/actor differs from genuine parent')
    for name in ('assets','before_models','after_models','schedule','producer'):
        io.require(io.pin(control[name]['path'])==control[name],'Changed derivation input: '+name)
    _,assets=io.document(control['assets']['path'])
    io.require(assets['same_graph_and_skeleton_bindings']and assets['same_primary_name_coverage']and
        not assets['physical_hierarchy']['common_parent_differences']and
        not assets['physical_hierarchy']['only_first']and not assets['physical_hierarchy']['only_second']and
        [m['model']for m in assets['models']]==[PHOENIX,BALKAN],
        'Shared compiled animation bindings and exact named hierarchy required')
    io.require(io.pin(assets['index']['path'])==assets['index'],'Installed reference asset directory changed')
    _,before=io.document(control['before_models']['path']);_,after=io.document(control['after_models']['path'])
    _,schedule=io.document(control['schedule']['path'])
    io.require(model_schedule(before,parent['local_player'])==schedule,'Derived schedule is not the one typed model change')
    io.require(after['source_demo_sha256']==control['candidate']['sha256']and
        len(after['matches'])==len(before['matches'])and all(r['warning_paths']==[BALKAN+'_c']and
        r['value']==f'U64({resource_id(BALKAN)})'for r in after['matches']),'Complete verified target model references required')
    normalized={**after,'matches':[{**r,'resource_id':f'0x{resource_id(PHOENIX):016X}',
        'warning_paths':[PHOENIX+'_c'],'value':f'U64({resource_id(PHOENIX)})'}for r in after['matches']]}
    io.require(model_schedule(normalized,parent['local_player'])==schedule,'Target model assignment coverage differs')
    count=len(schedule['writes']);ticks={w['tick']for w in schedule['writes']};envelope=control['envelope']
    io.require(envelope['unchanged_raw_frames']==envelope['frames']-len(ticks)and
        {r['tick']for r in envelope['changed']}==ticks and len(envelope['changed'])==len(ticks)and
        envelope['all_other_network_messages_exact']and envelope['packet_clocks_and_entity_metadata_exact']and
        envelope['file_offsets_relocated_exactly']and control['complementary_field_bits']['excluded_model_fields']==count and
        control['model_substitutions']==count and len(control['complementary_field_bits']['ordered_field_writes_sha256'])==64,
        'Complete ordered complementary ordinary/checkpoint wire proof required')
    demo=control['candidate'];io.require(pin_demo(demo['path'])==demo,'Derived reference file changed')
    return dict(kind='derived_model_only',demo=demo,actors=actors,recording_build=int(parent['schema'].split('.')[1]),
        parent_source=source,parent_control=parent_ref,derivation=reference,static_assets=control['assets'],
        native_compatibility_qualified=False,expected_model=BALKAN,
        limitations='Model-only derived playback reference; source animation/input/timing bits are conserved. Current native binding and calibration remain separate.')
