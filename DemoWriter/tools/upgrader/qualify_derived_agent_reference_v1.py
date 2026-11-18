"""Check sampled native model/resource/cache execution of a conserved control.

This qualifies the explicit derived reference for a continuity calibration,
not its source pose accuracy, renderer visibility or the whole converter.
"""
import argparse
import bisect
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import read_demo,pin_demo
from .current_toolset_v1 import Toolset
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import packet_server_clock
from .current_capture_2000939.validate_recorded_reference_2000946_v1 import validate
from .prove_shared_agent_assets_v1 import BALKAN
from tools import restore_probe as wire

ORDER='B3D7046B278C307F6B36A87B48EC9B61412891D9EB561C8CB767912DBEC359E2'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--observation',type=Path,required=True);parser.add_argument('--audit',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase qualification required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    nr,native=document(args.observation);ar,audit=document(args.audit)
    io.require(native['schema']=='owned-readonly-derived-control-playback.2000946.v1'and
        native['state']=='observations_collected'and not native['failures']and native['process_exit_code']==0 and
        all(native[k]for k in ('owned_process_closed','source_unchanged','runtime_unchanged','alias_removed',
            'fps_limit_controls_restored','adapter_sources_unchanged')),'Closed unchanged current native reference required')
    dr,derivation=io.document(native['source_roster']['path']);io.require(dr==native['source_roster'],'Derivation receipt changed')
    validated=validate(derivation,dr)
    io.require(validated['kind']=='derived_model_only'and validated['demo']==native['demo']==audit['candidate']and
        audit['source']==derivation['source']and audit['observation']==nr and audit['rows']and
        all(row['source_active_weapon_matches']for row in audit['rows'])and
        audit['source_clock_added_offset']==0,'Exact unchanged source-state audit required')
    io.require(all(row['pawn_model']==BALKAN and row['bone_order_sha256']==ORDER for row in audit['rows']),
        'Every running row must use the exact candidate model and bone order')
    tools=Toolset();data=read_demo(native['demo']['path']);cls=class_id(data,'CCSPlayerPawn')
    labels={f[2]for f in wire.frames(data)if f[1]&~64 in (7,13)and f[2]!=0xffffffff}
    clock=packet_server_clock(data,labels);server_ticks=sorted(clock)
    checks=[];queries=[];table=None
    for sample in native['samples']:
        io.require(sample['requested_tick']==sample['actual_paused_console_label']and sample['console_label_stable']and
            not sample['errors']and not sample['scene_errors']and len(sample['actors'])==1,'Stable exact native point required')
        actor=sample['actors'][0];context=actor['task_serialization_context'];resources=actor['task_resources']
        masks=actor['task_mask_bindings'];cache=actor['task_pose_cache'];state=actor['task_wire_state']
        io.require(actor['two_pass_equal']and actor['pawn']['model_name']==BALKAN and
            actor['pawn']['bone_order_sha256']==ORDER and len(actor['pawn']['records'])==86,
            'Matching paired physical Balkan rig required')
        io.require(all(x['two_pass_equal']for x in (context,resources,masks,cache,state,actor['native_weapon_identity']))and
            context['recipe_version']==state['version']==65539 and context['resource_index_bits']==11 and
            resources['resource_count']==1041 and resources['complete_table']and not resources['unresolved_indices']and
            context['mask_index_bits']==4 and masks['context_to_definition_index']==list(range(12)),
            'Complete current resource/mask/context bindings required')
        actual=[(e['index'],e.get('resource_id'),e.get('name'))for e in resources['entries']]
        if table is None:table=actual
        io.require(actual==table,'Resource table order changed between reference phases')
        primary=[p for g in cache['groups']if g['cache_id']==0 for p in g['poses']if p.get('primary_skeleton')]
        io.require(len(primary)==1 and primary[0]['bone_count']==75 and primary[0]['local_equals_reference']is False,
            'Animated shared primary pose cache required')
        global_tick=actor['raw_clock']['tick_candidate'];at=bisect.bisect_right(server_ticks,global_tick)-1
        io.require(at>=0 and server_ticks[at]==global_tick,'Explicit packet clock for native point required')
        label=sample['actual_paused_console_label']
        io.require(sample['demo_player_before']['normalized_tick_readonly_candidate']==label==
            sample['demo_player_after']['normalized_tick_readonly_candidate'],
            'Independent stable readhead and console labels must agree')
        body=bytes.fromhex(state['candidate_dynamic_data_hex'])
        queries.append(dict(tick=label,entity_id=actor['index'],class_id=cls,serial=actor['source_wire_handle']>>14,
            field_paths=[[9,35],[9,33]]+[[9,33,i]for i in range(len(body))]))
        checks.append(dict(console_label=sample['actual_paused_console_label'],source_packet_label=label,
            native_global_tick=global_tick,version=state['version'],payload_hex=body.hex(),
            raw_clock_mapped_source_label=clock[global_tick],
            primary_graph_binding_present=masks['primary_graph']is not None,
            item=actor['native_weapon_identity']['values']['m_iItemDefinitionIndex']))
    query=args.out.with_suffix('.temporary-query.json')
    io.require(not query.exists(),'Fresh temporary resident query required')
    with query.open('x',encoding='utf8',newline='')as f:json.dump(dict(queries=queries),f)
    raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),native['demo']['path'],str(query)],timeout=120)
    io.require(len(raw)<2*1024**2,'Bounded resident reference audit required');resident={}
    for row in json.loads(raw):resident.setdefault(row['tick'],{})[tuple(row['field_path'])]=row['value']
    for check in checks:
        values=resident[check['source_packet_label']];body=bytes.fromhex(check['payload_hex'])
        io.require(values[9,35]==f"I32({check['version']})"and values[9,33]==f'U32({len(body)})'and
            bytes(int(values[9,33,i][4:-1])for i in range(len(body)))==body,'Native serialized task bytes differ from exact paused readhead state')
    tools.check_unchanged();io.require(io.pin(args.observation)==nr and io.pin(args.audit)==ar and pin_demo(native['demo']['path'])==native['demo'],
        'Native qualification inputs changed')
    report=dict(schema='model-only-reference-native-qualification.2000946.v1',producer=io.pin(__file__),
        derivation=dr,reference=native['demo'],parent_source=derivation['source'],observation=nr,source_weapon_audit=ar,
        native_model_resource_cache_checks_passed=True,all_source_weapon_handles_match=True,
        accepted_frames=len(audit['rows']),physical_bones=86,primary_cache_bones=75,resource_count=1041,
        mask_count=12,checks=checks,temporary_query=io.pin(query),reference_kind='derived_model_only',
        resident_state_join='Stable exact paused console label, independently confirmed by before/after read-only demo-player provider labels. Raw client-clock-to-NET mapping is retained separately and is not used as the resident-state label.',
        original_source_pose_accuracy_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False,
        limitations='Scoped current native execution of a one-model-change control. Source animation/input bits and timing are conserved. The primary-graph definition slot may be null; no observed root definition binding is invented. A fresh candidate must follow independent frozen continuity calibration.')
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2);f.write('\n')
    print(io.pin(args.out));return 0


if __name__=='__main__':raise SystemExit(main())
