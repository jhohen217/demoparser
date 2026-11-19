"""Cold-check private setter predictions and independently recorded move types."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .actual_move_type_values_2000947_v1 import actual_move_type
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .extract_original_body_inputs_v1 import chain,source_value
from .external_cs2_upgrader_v1 import wire
from .audit_running_pose_v1 import packet_server_clock
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('control','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);cr,c=document(a.control);control=c['actual_move_type_control'];pr,plan=document(Path(control['plan']['path']))
    io.require(pr==control['plan']and c['owned_process_closed']and c['process_exit_code']==0 and c['runtime_unchanged']and c['sources_unchanged']
        and control['settings_restored']and control['restored_controller_noclip']is False,'Closed restored owned actual-type control required')
    for ref in(plan['producer'],plan['reader'],plan['primitive'],plan['profile']):io.require(io.pin(ref['path'])==ref,'Sealed actual-type source changed')
    windows=control['windows'];io.require([w['case']for w in windows]==[v['name']for v in plan['cases']],'Complete prescribed cases required')
    rows=[row for window in windows for row in window['rows']];ticks=sorted({r['global_tick_candidate']for r in rows})
    source=c['recorded_demo'];io.require(pin_demo(source['path'])==source,'Untouched genuine source required')
    data=Path(source['path']).read_bytes()
    labels={f[2]for f in wire.frames(data)if f[1]&~64 in(7,13)and f[2]>=2}
    available=packet_server_clock(data,labels)
    io.require(set(ticks)<=set(available),'Every native observation requires a real SourceTV packet clock')
    clocks={t:available[t]for t in ticks}
    serializers,schema=schema_from_demo(data,cramjam.snappy.decompress_raw)
    descriptor=chain(serializers,'CCSPlayerPawn',('m_MoveType',));pc=class_id(data,'CCSPlayerPawn')
    controller_fields=[f['var_name']for key,fs in serializers.items()if key[0]=='CCSPlayerController'for f in fs]
    fields_present='m_bNoClipEnabled'in controller_fields
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase actual-type audit required')
    query=a.out.with_suffix('.temporary-query.json');io.require(not query.exists(),'Fresh query required')
    ident=dict(entity_id=c['local_player']['pawn_index'],serial=c['local_player']['pawn_wire_handle']>>14,class_id=pc)
    query.write_text(json.dumps(dict(queries=[dict(tick=clocks[t],field_paths=[descriptor['path']],**ident)for t in ticks])),encoding='utf8')
    tools=Toolset();reply=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(query)],timeout=180)
    io.require(len(reply)<4*1024**2,'Bounded source move-type reply required')
    fields,duplicates=reconcile(json.loads(reply),{f[2]for f in wire.frames(data)if f[1]&~64==13})
    by_label={label:t for t,label in clocks.items()};packet={}
    for row in fields:
        io.require(all(row[k]==v for k,v in ident.items())and row['field_path']==descriptor['path']
            and row['schema_type']==descriptor['schema_type']and row['tick']in by_label,'Exact recorded movement-type generation/schema required')
        tick=by_label[row['tick']];io.require(tick not in packet,'Unique packet type required');packet[tick]=source_value(row['value'])
    io.require(set(packet)==set(ticks),'Complete packet movement types required')
    summaries=[];errors=[]
    for window,case in zip(windows,plan['cases']):
        points=window['rows'];different=0;types=collections.Counter();mismatches=[]
        for row in points:
            values=row['actual_type_inputs'];predicted=actual_move_type(**values);tick=row['global_tick_candidate']
            reasons=[]
            if predicted!=row['actual_move_type']or predicted!=row['predicted_actual_move_type']:reasons.append('actual_value')
            if packet[tick]!=values['network_move_type']:reasons.append('recorded_network_type')
            if values['controller_noclip']is not case['noclip']:reasons.append('declared_noclip_case')
            if values['parent_has_owner']or row['actual_type_raw']['parent']!=0:reasons.append('outside_unparented_scope')
            if reasons:mismatches.append(dict(tick=tick,reasons=reasons))
            different+=predicted!=values['network_move_type'];types[f"{values['network_move_type']}->{row['actual_move_type']}"]+=1
        passed=len(points)>=plan['policy']['minimum_observations_per_case']and not mismatches
        if case['noclip']:passed=passed and different>=plan['policy']['minimum_network_actual_differences_in_noclip']
        summaries.append(dict(case=case['name'],observations=len(points),network_to_actual=dict(types),different_values=different,mismatches=mismatches,passed=passed))
        errors.extend(mismatches)
    tools.check_unchanged();io.require(io.pin(a.control)==cr and pin_demo(source['path'])==source,'Capture source changed')
    result=dict(schema='actual-move-type-control-audit.2000947.v1',producer=io.pin(__file__),control=cr,plan=pr,recorded_demo=source,
        source_schema=schema,source_descriptor=descriptor,source_pawn=ident,toolset=tools.receipt(),packet_move_types=[dict(server_tick=t,source_label=clocks[t],value=packet[t])for t in ticks],
        identical_checkpoint_fields=duplicates,observations=len(rows),mismatch_count=len(errors),windows=summaries,passed=all(v['passed']for v in summaries),
        recorded_controller_noclip_field_present=fields_present,private_flag_used_only_as_native_validation_input=True,
        native_scope='Only unparented owned normal/noclip/restored movement. No parented/ladder coverage or old-source private-input mapping is implied.',
        conversion_qualified=False,temporary_query=str(query))
    with a.out.open('x',encoding='utf8')as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),observations=len(rows),windows=summaries,passed=result['passed'])))
    return 0 if result['passed']else 2


if __name__=='__main__':raise SystemExit(main())
