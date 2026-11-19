"""Join exact SourceTV packet clocks/bases to the fresh live recoil cohort.

No label offset is fitted. Integer packet server ticks identify the observed
global ticks. The tested live domain has fraction0, owner-world0 and no damage
bypass; the network m_nWorldGroupID is retained separately and never substituted
for the server identity's owner-world ID.
"""
import argparse
import collections
import copy
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .dockcase_output_path_v1 import fresh_directory
from .current_toolset_v1 import Toolset
from .external_cs2_upgrader_v1 import wire,event_rows
from .audit_running_pose_v1 import packet_server_clock
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile
from .demo_file_io_v1 import pin_demo
from .source_aim_values_v1 import f32
from .live_server_recoil_values_2000947_v2 import evaluate

PAWN=('m_angEyeAngles','m_predictableBaseTick','m_predictableBaseTickInterpAmount','m_predictableBaseAngle',
    'm_predictableBaseAngleVel','m_unpredictableBaseTick','m_unpredictableBaseAngle','m_nWorldGroupID')
RULES=('m_nTotalPausedTicks','m_nPauseStartTick','m_bGamePaused')

def typed(value):
    kind,text=value.split('(',1);io.require(text.endswith(')'),'Typed field required');text=text[:-1]
    if kind=='VecXYZ':return [f32(v)for v in json.loads(text)]
    if kind=='F32':return f32(float(text))
    if kind in('I32','U32'):return int(text)
    if kind=='Bool':return json.loads(text)
    raise ValueError('Unsupported source input type: '+kind)

def recoil(values):
    return dict(predictable=dict(angle=values['m_predictableBaseAngle'],velocity=values['m_predictableBaseAngleVel'],
        time=dict(tick=values['m_predictableBaseTick'],fraction=values['m_predictableBaseTickInterpAmount'])),
        unpredictable=dict(angle=values['m_unpredictableBaseAngle'],time=dict(tick=values['m_unpredictableBaseTick'],fraction=0.)))

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for k in('control','comparison','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,control=document(a.control);qr,comparison=document(a.comparison)
    io.require(comparison['control']==cr and comparison['numeric_domain_pass']and comparison['schema']=='live-server-recoil-comparison.2000947.v2',
        'Successful fresh prior-base native comparison required')
    source=control['recorded_demo'];io.require(pin_demo(source['path'])==source,'Exact untouched SourceTV recording required')
    native=[dict(case=w['case'],row_index=i,**r)for w in control['live_server_recoil']['windows']for i,r in enumerate(w['rows'])]
    io.require(all(r['server_recoil']['global_fraction']==0 and r['server_recoil']['owner_world']==0 and not r['server_recoil']['damage_bypass_raw']for r in native),
        'Explicit zero-fraction, owner-world0, no-damage control domain required')
    demo=Path(source['path']);data=demo.read_bytes();frames=list(wire.frames(data));labels=sorted({r[2]for r in frames if r[1]&~64 in(7,13)and r[2]>=2})
    clock=packet_server_clock(data,labels);ticks=sorted({t for r in native for t in(r['global_tick_candidate']-1,r['global_tick_candidate'])})
    io.require(set(ticks)<=set(clock),'Every exact current and prior server tick must be recorded')
    checkpoints={f[2]for f in frames if f[1]&~64==13};tools=Toolset();a.out.mkdir();definitions=[];duplicates=[];temporary=[]
    def fields(queries,name):
        path=a.out/(name+'.json');temporary.append(path)
        with path.open('x',encoding='utf8')as f:json.dump(dict(queries=queries),f)
        definitions.append(dict(path=str(path),queries=queries))
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(path)],timeout=180)
        io.require(len(raw)<16*1024**2,'Bounded typed source reply required')
        rows,repeat=reconcile(json.loads(raw),checkpoints);duplicates.extend(repeat);return rows
    local=control['local_player'];pawn=dict(entity_id=local['pawn_index'],serial=local['pawn_wire_handle']>>14,class_id=class_id(data,'CCSPlayerPawn'))
    io.require(local['pawn_wire_handle']&0x3fff==pawn['entity_id'],'Exact recorded pawn projection required')
    events=json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),str(demo)],timeout=60))
    rule_lives={(e['entity'],e['serial'],e['class_id'])for e in events if e['kind']=='create'and e['class_name']=='CCSGameRulesProxy'}
    io.require(len(rule_lives)==1,'One complete SourceTV GameRules lifetime required');entity,serial,cid=next(iter(rule_lives));rules=dict(entity_id=entity,serial=serial,class_id=cid)
    paths={};schemas={}
    for role,identity,names in [('pawn',pawn,PAWN),('rules',rules,RULES)]:
        seed=fields([dict(tick=clock[ticks[0]],field_paths=[],**identity)],role+'-seed');selected={}
        for name in names:
            matches=[r for r in seed if r['field_name'].endswith('.'+name)]
            io.require(len(matches)==1,'Unique exact source field required: '+name);selected[name]=matches[0]['field_path'];schemas[name]=dict(field=matches[0]['field_name'],type=matches[0]['schema_type'])
        paths[role]=selected
    values=collections.defaultdict(dict);by_label={clock[t]:t for t in ticks}
    for start in range(0,len(ticks),96):
        chunk=ticks[start:start+96];queries=[dict(tick=clock[t],field_paths=list(paths[role].values()),**identity)for t in chunk for role,identity in [('pawn',pawn),('rules',rules)]]
        for r in fields(queries,f'inputs-{start:04}'):
            role='pawn'if r['entity_id']==pawn['entity_id']else'rules';expected=pawn if role=='pawn'else rules
            io.require(all(r[k]==v for k,v in expected.items())and r['tick']in by_label,'Exact source generation required')
            matches=[n for n,path in paths[role].items()if path==r['field_path']];io.require(len(matches)==1,'Exact selected source path required')
            tick=by_label[r['tick']];name=matches[0];io.require(name not in values[tick],'Duplicate source value');values[tick][name]=typed(r['value'])
    io.require(set(values)==set(ticks)and all(set(v)==set(PAWN+RULES)for v in values.values()),'Every source input for every current/prior tick required')
    scored=[]
    for row in native:
        tick=row['global_tick_candidate'];now=values[tick];before=values[tick-1];trial=copy.deepcopy(row);trial['eye_angles']=now['m_angEyeAngles'];r=trial['server_recoil']
        r.update(recoil(now));r.update(global_tick=tick,global_fraction=0.,rules=dict(total_paused_ticks=now['m_nTotalPausedTicks'],pause_start_tick=now['m_nPauseStartTick'],game_paused=now['m_bGamePaused']))
        previous=copy.deepcopy(trial);previous['global_tick_candidate']=tick-1;previous['server_recoil'].update(recoil(before))
        prediction=evaluate(trial,previous);errors=dict(yaw=abs(prediction['yaw']-row['values']['aim_yaw']),pitch=abs(prediction['pitch']-row['values']['aim_pitch']))
        scored.append(dict(case=row['case'],row_index=row['row_index'],server_tick=tick,source_label=clock[tick],prior_source_label=clock[tick-1],
            packet_current_bases_match_native=all(recoil(now)[k]==row['server_recoil'][k]for k in('predictable','unpredictable')),
            packet_eye_matches_native=now['m_angEyeAngles']==row['eye_angles'],network_world_group_id=now['m_nWorldGroupID'],actual_owner_world=row['server_recoil']['owner_world'],
            prediction=prediction,observed=dict(yaw=row['values']['aim_yaw'],pitch=row['values']['aim_pitch']),absolute_error=errors,
            passes=max(errors.values())<=comparison['maximum_angle_error_limit']))
    actual_events=event_rows(demo);fires=[e for e in actual_events if e['name']=='weapon_fire']
    io.require(len(fires)==36 and all(e['keys']['weapon']=='weapon_ak47'for e in fires),'All36genuine AK discharges required')
    failures=[r for r in scored if not r['passes']];tools.check_unchanged();io.require(pin_demo(demo)==source and io.pin(a.control)==cr and io.pin(a.comparison)==qr,'Source/native evidence changed')
    result=dict(schema='live-server-recoil-source-binding.2000947.v1',producer=io.pin(__file__),control=cr,native_comparison=qr,recorded_demo=source,toolset=tools.receipt(),
        source_pawn=pawn,source_rules=rules,field_paths=paths,field_schemas=schemas,query_definitions=definitions,identical_checkpoint_fields=duplicates,
        source_inputs=[dict(server_tick=t,source_label=clock[t],values=values[t])for t in ticks],rows=scored,observations=len(scored),source_packet_inputs=len(ticks),mismatches=failures,
        maximum_error=max(max(r['absolute_error'].values())for r in scored),same_limit=comparison['maximum_angle_error_limit'],source_recorded_weapon_fires=len(fires),
        source_current_bases_match_native=sum(r['packet_current_bases_match_native']for r in scored),source_eye_matches_native=sum(r['packet_eye_matches_native']for r in scored),
        network_world_group_ids=sorted({r['network_world_group_id']for r in scored}),actual_owner_world_ids=sorted({r['actual_owner_world']for r in scored}),
        packet_server_tick_join_exact=True,offset_fitted=False,numeric_binding_pass=not failures,
        scope='This fresh current recording, actual integer server clock, prior packet bases, current packet eye/pause fields, declared owner-world0/fraction0/no-damage domain. Network world-group field is not used as owner-world.',
        old_source_recoil_transfer_qualified=False,paused_or_damage_transition_qualified=False,conversion_qualified=False)
    output=a.out/'binding.json'
    with output.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(output),observations=len(scored),mismatches=len(failures),maximum_error=result['maximum_error'],current_base_exact=result['source_current_bases_match_native'],eye_exact=result['source_eye_matches_native'])))
    return 0 if not failures else 1

if __name__=='__main__':raise SystemExit(main())
