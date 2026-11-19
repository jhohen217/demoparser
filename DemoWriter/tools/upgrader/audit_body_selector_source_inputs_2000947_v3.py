"""Bind current SourceTV movement type/flags to native selector observations.

Only these two fields become recorded inputs here. Continuous private state,
effective Aim and ground intent remain explicit native validation roles.
"""
import argparse
import collections
import json
from pathlib import Path
import struct
import subprocess
import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .external_cs2_upgrader_v1 import wire
from .audit_running_pose_v1 import packet_server_clock
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .extract_original_body_inputs_v1 import chain,source_value
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile
from .audit_live_server_ground_2000947_v2 import state as ground_state
from .ground_body_values_2000947_v1 import input_vector
from .body_selector_values_2000947_v2 import update
from .source_scene_origin_v1 import origin


def full_state(row):
    raw=bytes.fromhex(row['state_hex'])
    return dict(ground_state(row),current_move_type=raw[0x18],was_on_ground=raw[0x1c],
        flag58=raw[0x58],air_action=raw[0x1b])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('control','out'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--scope',choices=('ground','air','selector'),required=True)
    p.add_argument('--pulse-mode',choices=('none','rising_departure','declared_jump_departure'),required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,c=document(a.control)
    live=c['live_server_selector']if a.scope=='selector'else c['live_server_ground']if a.scope=='ground'else c['live_server_orientation']
    io.require(c['owned_process_closed']and c['process_exit_code']==0 and c['runtime_unchanged']and c['sources_unchanged']and live['settings_restored'],
        'Exact closed restored source control required')
    source=c['recorded_demo'];io.require(pin_demo(source['path'])==source,'Untouched genuine SourceTV source required')
    data=Path(source['path']).read_bytes();frames=list(wire.frames(data));labels=sorted({f[2]for f in frames if f[1]&~64 in(7,13)and f[2]>=2})
    clocks=packet_server_clock(data,labels);native=[r for w in live['windows']for r in w['rows']]
    ticks=sorted({r['global_tick_candidate']for r in native});io.require(set(ticks)<=set(clocks),'Every observed native tick needs its actual recorded clock')
    serializers,schema=schema_from_demo(data,cramjam.snappy.decompress_raw)
    descriptors={name:chain(serializers,'CCSPlayerPawn',(name,))for name in('m_MoveType','m_fFlags')}
    if a.pulse_mode in('rising_departure','declared_jump_departure'):
        for name in('m_cellX','m_cellY','m_cellZ','m_vecX','m_vecY','m_vecZ'):
            descriptors[name]=chain(serializers,'CCSPlayerPawn',('CBodyComponent',name))
    identity=dict(entity_id=c['local_player']['pawn_index'],serial=c['local_player']['pawn_wire_handle']>>14,class_id=class_id(data,'CCSPlayerPawn'))
    checkpoints={f[2]for f in frames if f[1]&~64==13};tools=Toolset();a.out.mkdir();query=a.out/'temporary-query.json';values=collections.defaultdict(dict);repeats=[]
    reverse={tuple(v['path']):k for k,v in descriptors.items()};by_label={clocks[t]:t for t in ticks}
    for offset in range(0,len(ticks),128):
        part=ticks[offset:offset+128];queries=[dict(tick=clocks[t],field_paths=[d['path']for d in descriptors.values()],**identity)for t in part]
        query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(source['path']),str(query)],timeout=180)
        io.require(len(raw)<8*1024**2,'Bounded two-field source reply required');rows,duplicate=reconcile(json.loads(raw),checkpoints);repeats.extend(duplicate)
        for row in rows:
            io.require(all(row[k]==v for k,v in identity.items())and row['tick']in by_label,'Exact source pawn lifetime required')
            name=reverse[tuple(row['field_path'])];tick=by_label[row['tick']]
            io.require(name not in values[tick]and row['schema_type']==descriptors[name]['schema_type'],'Exact unique source selector field required')
            values[tick][name]=source_value(row['value'])
    io.require(set(values)==set(ticks)and all(set(v)==set(descriptors)for v in values.values()),'Complete recorded selector inputs required')
    flag_mismatches=[dict(tick=r['global_tick_candidate'],packet=values[r['global_tick_candidate']]['m_fFlags'],native=r['flags'])for r in native if values[r['global_tick_candidate']]['m_fFlags']!=r['flags']]
    move_mismatches=[dict(tick=r['global_tick_candidate'],packet=values[r['global_tick_candidate']]['m_MoveType'],native=r['network_move_type'])for r in native if 'network_move_type'in r and values[r['global_tick_candidate']]['m_MoveType']!=r['network_move_type']]
    points=[]
    for w in live['windows']:
        for before,after in zip(w['rows'],w['rows'][1:]):
            why=[];tick=after['global_tick_candidate'];now=values[tick]
            if tick!=before['global_tick_candidate']+1:why.append('missing_prior_tick')
            if any(before[k]!=after[k]for k in('pawn_full_handle','controller_full_handle')):why.append('generation_changed')
            if a.scope=='air'and now['m_fFlags']&1:why.append('outside_air_scope_without_saved_ground_intent')
            if any(r['simulation_tick']!=r['global_tick_candidate']for r in(before,after)):why.append('simulation_clock_not_current')
            if any(r['values']['previous_aim_yaw']!=r['values']['aim_yaw']for r in(before,after)):why.append('after_update_copy_not_ready')
            point=dict(case=w['case'],tick=tick,source_label=clocks[tick],eligible=not why,exclusion_reasons=why)
            if not why:
                ground=None
                if a.scope=='ground'or a.scope=='selector'and now['m_fFlags']&1:
                    raw=bytes.fromhex(after['state_hex']);m=after['ground_motion_inputs']
                    ground=dict(horizontal_speed=after['values']['horizontal_speed'],maxspeed=after['values']['maxspeed'],body_tick=tick,
                        weapon_gameplay_state=after['stationary_weapon_input']['gameplay_state'],intent=input_vector(m['forward'],m['left']),
                        velocity_direction=list(struct.unpack_from('<3f',raw,0x90)),duck_amount=m['duck'])
                pulse=False
                if a.pulse_mode in('rising_departure','declared_jump_departure'):
                    prior=values[tick-1];pulse=bool(prior['m_fFlags']&1)and not bool(now['m_fFlags']&1)and origin(now)[2]>origin(prior)[2]
                    if a.pulse_mode=='declared_jump_departure':pulse=pulse and w['case'].startswith('jump_')
                prediction=update(full_state(before),scene_body_yaw=before['scene_absolute_angles'][1],aim_yaw=after['values']['aim_yaw'],
                    on_ground=bool(now['m_fFlags']&1),network_move_type=now['m_MoveType'],air_action_pulse=pulse,ground_inputs=ground)
                target=full_state(after);errors=[]
                for key,value in prediction['state'].items():
                    exact=struct.pack('<f',value)==struct.pack('<f',target[key])if isinstance(value,float)else value==target[key]
                    if not exact:errors.append(dict(field=key,predicted=value,observed=target[key]))
                if struct.pack('<f',prediction['body_yaw'])!=struct.pack('<f',after['values']['body_yaw']):errors.append(dict(field='body_yaw',predicted=prediction['body_yaw'],observed=after['values']['body_yaw']))
                point.update(prediction=prediction,air_action_pulse=pulse,errors=errors,exact=not errors)
            points.append(point)
    selected=[r for r in points if r['eligible']];misses=[r for r in selected if not r['exact']]
    windows=[]
    if a.scope=='selector':
        plan_ref,plan=io.document(live['plan']['path'])
        io.require(plan_ref==live['plan']and c['state']=='observations_collected'
            and [w['case']for w in live['windows']]==[w['name']for w in plan['cases']]
            and plan['primitive']==io.pin(Path(update.__code__.co_filename))
            and io.pin(plan['ground_primitive']['path'])==plan['ground_primitive']
            and all('network_move_type'in r for r in native),'Complete exact sealed selector control/primitive required')
        for w in live['windows']:
            accepted=[r for r in selected if r['case']==w['case']];air=[r for r in accepted if r['prediction']['state']['current_move_type']==2]
            departures=sum(r['prediction']['state']['air_action']==(1 if w['case'].startswith('jump_')else 2)for r in accepted)
            native_by_tick={r['global_tick_candidate']:r for r in w['rows']}
            dynamic=sum(abs(r['prediction']['computed_aim_speed'])>64. for r in air)
            floors=len(accepted)>=40 and len(air)>=10 and dynamic>=1 and departures>=1
            windows.append(dict(case=w['case'],eligible=len(accepted),air=len(air),dynamic_air=dynamic,departures=departures,coverage_floors_pass=floors))
    tools.check_unchanged();io.require(pin_demo(source['path'])==source and io.pin(a.control)==cr,'Selector source evidence changed')
    doc=dict(schema='body-selector-source-input-audit.2000947.v3',producer=io.pin(__file__),control=cr,scope=a.scope,recorded_demo=source,source_schema=schema,
        descriptors=descriptors,source_pawn=identity,toolset=tools.receipt(),source_inputs=[dict(server_tick=t,source_label=clocks[t],values=values[t])for t in ticks],
        source_flag_mismatches=flag_mismatches,source_move_type_mismatches=move_mismatches,observations=len(native),source_flags_exact=len(native)-len(flag_mismatches),network_move_types=sorted({v['m_MoveType']for v in values.values()}),
        rows=points,eligible_pairs=len(selected),bit_exact_pairs=len(selected)-len(misses),mismatch_count=len(misses),identical_checkpoint_fields=repeats,
        selector_source_field_binding_pass=not flag_mismatches and not move_mismatches and not misses,windows=windows,all_coverage_floors_pass=all(w['coverage_floors_pass']for w in windows),offset_fitted=False,
        roles='Network MoveType/flags and optional rising-departure pulse come from SourceTV. Effective Aim,continuous prior private state/scene yaw and ground movement/weapon inputs remain native validation inputs,not an old-demo reconstruction.',
        pulse_mode=a.pulse_mode,pulse_rule='Explicit controlled-domain inference:previous packet grounded,current packet airborne and rising recorded Z. Not a recorded current-build usercmd and not general boost/fall classification.',spawn_reset_or_ladder_qualified=False,old_source_intent_or_velocity_qualified=False,conversion_qualified=False,
        temporary_query=io.pin(query))
    path=a.out/'binding.json'
    with path.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(report=io.pin(path),observations=len(native),flags_exact=doc['source_flags_exact'],eligible=len(selected),mismatches=len(misses),windows=windows)))


if __name__=='__main__':main()
