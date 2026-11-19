"""Export complete original pawn/body/recoil histories without raw field dumps.

This is a source catalog, never a pose recipe or an old/new semantic mapping.
Legacy recoil and network movement maximum retain their original names/types.
No velocity is invented from positions; missing fields remain explicit nulls.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import R22_SHA,wire,payload,one_field
from .extract_legacy_action_intents_v1 import actual_clocks
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .audit_external_player_state_v1 import class_id
from .audit_live_server_recoil_source_binding_2000947_v1 import typed
from .checkpoint_field_observations_v1 import reconcile
from .source_state_deltas_v1 import States,verify,canonical

ROOT_FIELDS=('m_angEyeAngles','m_iHealth','m_lifeState','m_fFlags','m_hGroundEntity','m_hController',
    'm_MoveType','m_bIsWalking','m_flSimulationTime','m_flVelocityModifier','m_vecBaseVelocity',
    'm_aimPunchAngle','m_aimPunchAngleVel','m_aimPunchTickBase','m_aimPunchTickFraction','m_nWorldGroupID','m_PredictedDamageTags')
MOVEMENT=('m_flMaxspeed','m_flDuckAmount','m_flDuckSpeed','m_bDucked','m_bDucking','m_flFallVelocity')
CAMERA=('m_vecCsViewPunchAngle','m_nCsViewPunchAngleTick','m_flCsViewPunchAngleTickRatio')
BODY=('m_angRotation',*('m_'+part+axis for part in('cell','vec')for axis in'XYZ'),'m_PredFloatVariables','m_PredVectorVariables')
RULES=('m_nTotalPausedTicks','m_nPauseStartTick','m_bGamePaused','m_bServerPaused')

def source_value(value):
    if value.startswith('U64(')and value.endswith(')'):
        result=int(value[4:-1]);io.require(0<=result<1<<64,'Exact unsigned64 original value required');return result
    return typed(value)

def chain(serializers,root,names):
    roots=[k for k in serializers if k[0]==root];io.require(len(roots)==1,'Unique original serializer required')
    key=roots[0];path=[];ancestry=[]
    for at,name in enumerate(names):
        matches=[(i,f)for i,f in enumerate(serializers[key])if f['var_name']==name]
        io.require(len(matches)==1,'Unique original field required: '+'.'.join((root,*names)))
        i,field=matches[0];path.append(i);ancestry.append(field)
        if at<len(names)-1:
            key=(field['serializer_name'],field['serializer_version']or 0);io.require(key in serializers,'Registered original nested serializer required')
    vector=field['var_type'].startswith(('CNetworkUtlVectorBase<','CUtlVectorEmbeddedNetworkVar<'))
    return dict(path=path,names=list(names),schema_type=None if vector else field['var_type'],vector_length=vector,ancestry=ancestry)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--signals',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--reader',type=Path,required=True);p.add_argument('--reader-sha256',required=True)
    a=p.parse_args(argv);fresh_directory(a.out);reader=io.pin(a.reader);io.require(reader['sha256']==a.reader_sha256.upper(),'Explicit exact packet-provenance reader required')
    sr,signals=document(a.signals);source=signals['source'];io.require(pin_demo(source['path'])==source and source['sha256']==R22_SHA
        and signals['sparse_roundtrip_exact']and signals['controller_conflict_count']==0,'Exact original r22 roster/signals required')
    demo=Path(source['path']);data=demo.read_bytes();serializers,schema_ref=schema_from_demo(data,cramjam.snappy.decompress_raw)
    origin,clock,checkpoints=actual_clocks(demo);labels=sorted(clock)
    packet_frames={};by_label=collections.defaultdict(list)
    for ordinal,frame in enumerate(wire.frames(data)):
        kind=frame[1]&~64
        if kind not in(7,13)or frame[2]<1:continue
        packet=one_field(payload(frame),2)if kind==13 else payload(frame);messages=list(wire.messages(one_field(packet,3)))
        if not any(m[0]==55 for m in messages):continue
        ticks=[v for m in messages if m[0]==4 for n,wt,v,_ in wire.fields(m[1])if n==1 and wt==0]
        io.require(ticks==[origin+frame[2]],'Exact physical source packet clock required')
        packet_frames[ordinal]=dict(ordinal=ordinal,command=kind,label=frame[2],server_tick=ticks[0]);by_label[frame[2]].append(ordinal)
    io.require(set(by_label)==set(labels),'Every source clock needs an entity-bearing physical frame')
    io.require(labels==signals['observed_ticks']and origin==signals['origin'],'Exact complete original source clock required')
    actors=[entry['actor']for entry in signals['actors']];io.require(len(actors)==10 and len({r['pawn_wire']for r in actors})==10,'All ten original pawn generations required')
    descriptors={}
    for name in ROOT_FIELDS:descriptors[name]=chain(serializers,'CCSPlayerPawn',(name,))
    for prefix,names in [('CBodyComponent',BODY),('m_pMovementServices',MOVEMENT),('m_pCameraServices',CAMERA)]:
        for name in names:io.require(name not in descriptors,'Unique catalog field names required');descriptors[name]=chain(serializers,'CCSPlayerPawn',(prefix,name))
    descriptors['m_hActiveWeapon']=chain(serializers,'CCSPlayerPawn',('m_pWeaponServices','m_hActiveWeapon'))
    rd={name:chain(serializers,'CCSGameRulesProxy',('m_pGameRules',name))for name in RULES}
    pc=class_id(data,'CCSPlayerPawn');tools=Toolset();events=json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),str(demo)],timeout=180))
    rule_lives={(r['entity'],r['serial'],r['class_id'])for r in events if r['kind']=='create'and r['class_name']=='CCSGameRulesProxy'}
    io.require(len(rule_lives)==1,'Unique original rules lifetime required');entity,serial,cid=next(iter(rule_lives));rules=dict(entity_id=entity,serial=serial,class_id=cid)
    encoders={r['pawn_wire']:States()for r in actors};rules_encoder=States();unknown=collections.Counter();total_fields=0;alive=collections.Counter();batches=[];alternates=[];selected_frames={}
    reverse={tuple(d['path']):name for name,d in descriptors.items()};rules_reverse={tuple(d['path']):name for name,d in rd.items()}
    io.require(len(reverse)==len(descriptors)and len(rules_reverse)==len(rd),'Unique source paths required');a.out.mkdir();query=a.out/'temporary-query.json'
    for offset in range(0,len(labels),64):
        selected=labels[offset:offset+64];queries=[dict(tick=t,entity_id=r['pawn'],serial=r['pawn_wire']>>14,class_id=pc,field_paths=[d['path']for d in descriptors.values()])for t in selected for r in actors]
        queries.extend(dict(tick=t,field_paths=[d['path']for d in rd.values()],**rules)for t in selected)
        query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
        raw=subprocess.check_output([str(a.reader),str(demo),str(query)],timeout=180)
        io.require(len(raw)<32*1024**2,'Bounded complete body-input batch required');rows=json.loads(raw);total_fields+=len(rows);points=collections.defaultdict(dict);rule_points=collections.defaultdict(dict)
        for row in rows:
            ordinal=row['source_frame_ordinal'];meta=packet_frames.get(ordinal)
            io.require(meta is not None and meta['label']==row['tick']and meta['command']==row['source_frame_command'],'Actual physical frame provenance required')
            if row['class_id']==pc:
                handle=row['entity_id']|(row['serial']<<14);io.require(handle in encoders,'Unexpected original pawn lifetime');name=reverse[tuple(row['field_path'])];spec=descriptors[name];target=points[row['tick'],ordinal,handle]
            else:
                io.require(all(row[k]==v for k,v in rules.items()),'Original GameRules lifetime differs');name=rules_reverse[tuple(row['field_path'])];spec=rd[name];target=rule_points[row['tick'],ordinal]
            io.require(row['tick']in selected and name not in target and row['schema_type']==spec['schema_type'],'Exact typed source path/schema/packet required')
            if row['value']=='<absent/default>':value=None;unknown[name]+=1
            else:value=source_value(row['value'])
            target[name]=value
        for t in selected:
            ordinary=[o for o in by_label[t]if packet_frames[o]['command']==7];primary=max(ordinary or by_label[t]);selected_frames[t]=primary
            for ordinal in by_label[t]:
                io.require(set(rule_points[t,ordinal])==set(rd),'Complete per-frame original rules inputs required')
                for actor in actors:io.require(set(points[t,ordinal,actor['pawn_wire']])==set(descriptors),'Complete per-frame original pawn inputs required')
            rules_encoder.observe(t,clock[t]['server_tick'],rule_points[t,primary])
            for ordinal in by_label[t]:
                if ordinal==primary:continue
                def changes(other,base):return {k:v for k,v in other.items()if canonical(v)!=canonical(base[k])}
                alternates.append(dict(frame=packet_frames[ordinal],primary_frame_ordinal=primary,
                    rules_changes=changes(rule_points[t,ordinal],rule_points[t,primary]),
                    actor_changes=[dict(pawn_wire=actor['pawn_wire'],values=changes(points[t,ordinal,actor['pawn_wire']],points[t,primary,actor['pawn_wire']]))for actor in actors]))
            for r in actors:
                handle=r['pawn_wire'];values=points[t,primary,handle]
                encoders[handle].observe(t,clock[t]['server_tick'],values)
                if values['m_iHealth']is not None and values['m_iHealth']>0 and values['m_lifeState']==0:alive[handle]+=1
        batches.append(dict(first=selected[0],last=selected[-1],queries=len(queries),fields=len(rows),response_bytes=len(raw)))
        if offset%512==0:print(json.dumps(dict(packet_labels_done=offset+len(selected),total=len(labels),fields=total_fields)),flush=True)
    clocks=[(t,clock[t]['server_tick'])for t in labels];outputs=[]
    for actor in actors:
        handle=actor['pawn_wire'];e=encoders[handle];digest=e.digest.hexdigest().upper();verify(e.records,clocks,digest,len(labels));out=a.out/f"pawn-{actor['pawn']}-{handle>>14}.json"
        doc=dict(schema='original-body-input-actor.v1',actor=actor,columns=list(descriptors),records=e.records,samples=e.samples,source_digest=digest,alive_samples=alive[handle],sparse_roundtrip_exact=True,values_are_recorded_source=True,converted_values=False)
        with out.open('x',encoding='utf8')as f:json.dump(doc,f,separators=(',',':'))
        outputs.append(dict(actor=actor,catalog=io.pin(out),samples=e.samples,alive_samples=alive[handle],delta_records=len(e.records),source_digest=digest))
    rules_digest=rules_encoder.digest.hexdigest().upper();verify(rules_encoder.records,clocks,rules_digest,len(labels))
    source_schema_absence=all(f['var_name']!='m_vecVelocity'for key,fields in serializers.items()if key[0]=='CCSPlayerPawn'for f in fields)
    tools.check_unchanged();io.require(pin_demo(demo)==source and io.pin(a.signals)==sr and io.pin(a.reader)==reader,'Original source/roster/reader changed during export')
    report=dict(schema='original-body-input-catalog.v1',producer=io.pin(__file__),source=source,signals=sr,origin=origin,interval=signals['interval'],source_schema=schema_ref,
        clock=[dict(label=t,**clock[t],selected_frame_ordinal=selected_frames[t])for t in labels],checkpoints=checkpoints,source_packet_gaps=signals['packet_gaps'],actors=outputs,
        source_packet_frames=list(packet_frames.values()),alternate_snapshots=alternates,
        primary_role='Last physical ordinary packet at the label; checkpoint is the seed only when no ordinary packet exists. Every alternate physical snapshot is independently retained as exact deltas, not merged or discarded.',
        fields=descriptors,rules_fields=rd,rules_identity=rules,rules_records=rules_encoder.records,rules_source_digest=rules_digest,
        toolset=tools.receipt(),packet_reader=reader,audit_batches=batches,field_observations=total_fields,absent_default_counts=dict(unknown),
        actor_packet_cells=sum(e.samples for e in encoders.values()),alive_actor_packet_cells=sum(alive.values()),all_ten_actor_timelines_exported=True,sparse_roundtrips_exact=True,
        actual_pawn_velocity_field_present=not source_schema_absence,position_steps_claimed_physical_velocity=False,
        source_recoil_semantics='Legacy m_aimPunch* fields and int32 base tick, not current service fields or evaluated recoil',
        source_maxspeed_semantics='Recorded movement-service maximum only; not asserted to equal current animation-state weapon maximum',
        source_world_group_semantics='Network entity world group only; not server identity owner-world',
        dynamic_graph_arrays='Lengths retained only. No meaning is inferred for the538legacy cached floats; no full graph-state dump retained.',
        original_source_unchanged=True,native_or_candidate_values_used=False,candidate_changed=False,conversion_qualified=False,
        temporary_query=dict(path=str(query),reason='Reusable instruction only; definitions reproducible from clock, descriptors and exact generations. Retire after catalog verification.'))
    path=a.out/'catalog.json'
    with path.open('x',encoding='utf8')as f:json.dump(report,f,indent=2)
    print(json.dumps(dict(catalog=io.pin(path),actor_cells=report['actor_packet_cells'],alive_cells=report['alive_actor_packet_cells'],fields=total_fields,actor_output_bytes=sum(r['catalog']['bytes']for r in outputs))))

if __name__=='__main__':main()
