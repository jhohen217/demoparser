"""Build an explicitly derived agent control, preserving every animation/input bit.

This does not record gameplay or qualify native retargeting. The parent remains
the genuine control; the output must never be labelled an untouched recording.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo,read_demo
from .dockcase_output_path_v1 import fresh_directory
from .weapon_model_resources_v1 import payload,registered_before_playback
from .prove_shared_agent_assets_v1 import prove,PHOENIX,BALKAN
from .audit_body_aim_wire_bits_v1 import audit as audit_fields
from tools import restore_probe as wire
from tools.source2_resource_id import resource_id


def model_schedule(audit,local):
    rows=audit['matches'];io.require(1<=len(rows)<=32,'Bounded selected model assignments required')
    old=resource_id(PHOENIX);new=resource_id(BALKAN);packets={};snapshots=set();classes=set()
    for row in rows:
        io.require(row['record_kind']in('packet_write','effective_create_snapshot')and row['class_name']=='CCSPlayerPawn'and
            row['field_name'].endswith('.CBodyComponentBaseAnimGraph.m_hModel')and
            row['schema_type']=='CStrongHandle< InfoForResourceTypeCModel >'and
            row['entity_id']==local['pawn_index']and row['serial']==local['pawn_wire_handle']>>14 and
            row['warning_paths']==[PHOENIX+'_c']and row['resource_id']==f'0x{old:016X}'and row['value']==f'U64({old})',
            'Exact local typed Phoenix model assignments required')
        io.require(type(row['tick'])is int and 0<=row['tick']<=10000000 and type(row['class_id'])is int and
            0<=row['class_id']<65536 and type(row['field_path'])is list and 1<=len(row['field_path'])<=7 and
            all(type(x)is int and x>=0 for x in row['field_path']),'Bounded exact field identity required')
        key=(row['tick'],row['entity_id'],row['class_id'],row['serial'],tuple(row['field_path']))
        classes.add(row['class_id'])
        if row['record_kind']=='packet_write':
            io.require(key not in packets,'Duplicate packet assignment refused');packets[key]=row
        else:
            io.require(key not in snapshots,'Duplicate effective-create assignment refused');snapshots.add(key)
    io.require(len(classes)==1 and 1<=len(packets)<=16 and snapshots<=set(packets),
        'Every matched checkpoint create must have its exact packet model assignment')
    return dict(writes=[dict(tick=k[0],entity_index=k[1],class_id=k[2],serial=k[3],field_path=list(k[4]),
        value=dict(type='u64',value=new))for k in sorted(packets)])


def values(data,exclude=()):
    return [(n,w,v)for n,w,v,_ in wire.fields(data)if n not in exclude]


def envelope(source,target,allowed_ticks):
    allowed_ticks=set(allowed_ticks)
    before=list(wire.frames(source));after=list(wire.frames(target))
    io.require(len(before)==len(after)and before and before[0][0]==after[0][0]==16,
        'Complete equal frame counts and headers required')
    offsets={a[0]:b[0]for a,b in zip(before,after)}
    io.require(source[:8]==target[:8]==b'PBDEMS2\0'and all(offsets.get(a)==b for a,b in zip(
        struct.unpack_from('<II',source,8),struct.unpack_from('<II',target,8))),
        'Only exact file-frame offset relocation allowed in header')
    changed=[];unchanged=hashlib.sha256();network_messages=0
    for index,(a,b)in enumerate(zip(before,after)):
        io.require((a[1]&~64,a[2])==(b[1]&~64,b[2]),'Frame command/order/label differs')
        old=source[a[0]:before[index+1][0]if index+1<len(before)else len(source)]
        new=target[b[0]:after[index+1][0]if index+1<len(after)else len(target)]
        if old==new:unchanged.update(old);continue
        io.require(a[2]in allowed_ticks and a[1]&~64 in(7,13),'Only declared ordinary/checkpoint packets may differ')
        left,right=payload(a),payload(b)
        if a[1]&~64==13:
            io.require(values(left,(2,))==values(right,(2,)),'Checkpoint tables/metadata differ')
            packets_a=[v for n,w,v in values(left)if(n,w)==(2,2)]
            packets_b=[v for n,w,v in values(right)if(n,w)==(2,2)]
            io.require(len(packets_a)==len(packets_b)==1,'One checkpoint packet required')
            left,right=packets_a[0],packets_b[0]
        io.require(values(left,(3,))==values(right,(3,)),'Non-stream packet fields differ')
        streams_a=[v for n,w,v in values(left)if(n,w)==(3,2)]
        streams_b=[v for n,w,v in values(right)if(n,w)==(3,2)]
        io.require(len(streams_a)==len(streams_b)==1,'One packet message stream required')
        messages_a=list(wire.messages(streams_a[0]));messages_b=list(wire.messages(streams_b[0]))
        io.require(len(messages_a)==len(messages_b),'Message count differs')
        mutations=0
        for aa,bb in zip(messages_a,messages_b):
            io.require(aa[0]==bb[0],'Network message order/type differs');network_messages+=1
            if aa[1]==bb[1]:continue
            io.require(aa[0]==55 and values(aa[1],(7,13))==values(bb[1],(7,13)),
                'Only entity-data and its serialized-length metadata may differ')
            mutations+=1
        io.require(mutations==1,'One changed packet-entities message required')
        changed.append(dict(frame=index,tick=a[2],old_command=a[1],new_command=b[1],
            changed_message=55,changed_message_fields=[7,13]))
    io.require({c['tick']for c in changed}==allowed_ticks and len(changed)==len(allowed_ticks),'Every declared ordinary/checkpoint frame must be changed exactly once')
    return dict(frames=len(before),unchanged_raw_frames=len(before)-len(changed),
        unchanged_raw_frame_digest=unchanged.hexdigest().upper(),changed=changed,
        examined_changed_packet_messages=network_messages,all_other_network_messages_exact=True,
        packet_clocks_and_entity_metadata_exact=True,file_offsets_relocated_exactly=True)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--parent-control',type=Path,required=True)
    parser.add_argument('--writer',type=Path,required=True);parser.add_argument('--writer-sha256',required=True)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    out=fresh_directory(args.out);out.mkdir();parent_ref,parent=io.document(args.parent_control)
    io.require(parent['schema']in('native-weapon-idle-control.2000945.v1','native-weapon-idle-control.2000946.v1')and parent['state']=='observations_collected'and
        parent['owned_process_closed']and parent['process_exit_code']==0 and parent['runtime_unchanged']and
        parent['running_knife_control']['settings_restored'],'Closed genuine parent control required')
    source=pin_demo(parent['recorded_demo']['path']);io.require(source==parent['recorded_demo'],'Parent recording changed')
    writer=io.pin(args.writer);io.require(writer['sha256']==args.writer_sha256.upper(),'Pinned reviewed writer required')
    tools=Toolset();report=dict(schema='model-only-derived-agent-control.v2',producer=io.pin(__file__),
        parent_control=parent_ref,source=source,local_player=parent['local_player'],writer=writer,
        tools=tools.receipt(),reference_kind='derived_model_only',status='preparing',
        native_playback_qualified=False,calibration_qualified=False,conversion_qualified=False,promoted=False)
    def save():
        (out/'result.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    def store(name,obj):
        path=out/name
        with path.open('x',encoding='utf8',newline='')as f:json.dump(obj,f,indent=2);f.write('\n')
        return io.pin(path)
    def typed(path,name):
        dest=out/name;proc=subprocess.run([str(tools.tool('audit-typed-resource-handles')),str(path),str(ids),str(dest)],
            capture_output=True,text=True,timeout=120)
        dest.with_suffix('.log').write_text(proc.stdout+proc.stderr,encoding='utf8')
        io.require(proc.returncode==0,'Typed model audit failed');ref,result=io.document(dest)
        io.require(result['source_demo_sha256']==pin_demo(path)['sha256']and
            result['exporter_sha256']==io.pin(tools.tool('audit-typed-resource-handles'))['sha256'],
            'Typed model audit identity differs')
        return ref,result
    try:
        save();report['assets']=store('assets.json',prove())
        data=read_demo(source['path']);report['registrations']=registered_before_playback(data,{PHOENIX+'_c',BALKAN+'_c'})
        ids=out/'candidate-model-ids.json'
        store(ids.name,dict(candidate_path_resource_ids={p+'_c':f'0x{resource_id(p):016X}'for p in (PHOENIX,BALKAN)}))
        report['before_models'],before=typed(source['path'],'before-models.json')
        schedule=model_schedule(before,parent['local_player']);report['schedule']=store('schedule.json',schedule);save()
        target=out/'candidate.dem'
        creates={(r['tick'],r['entity_id'],tuple(r['field_path']))for r in before['matches']if r['record_kind']=='effective_create_snapshot'}
        stages=[]
        for name,flag,is_create in [('delta','--replace-existing-delta-writes',False),('create','--create-only',True)]:
            writes=[w for w in schedule['writes']if ((w['tick'],w['entity_index'],tuple(w['field_path']))in creates)==is_create]
            if writes:stages.append((name,flag,writes))
        current=Path(source['path']);report['model_write_stages']=[]
        for index,(name,flag,writes)in enumerate(stages):
            stage_schedule=store(name+'-schedule.json',dict(writes=writes))
            destination=target if index+1==len(stages)else out/(name+'-intermediate.dem')
            proc=subprocess.run([str(args.writer),flag,str(current),stage_schedule['path'],str(destination)],
                capture_output=True,text=True,timeout=120)
            (out/(name+'-scheduler.log')).write_text(proc.stdout+proc.stderr,encoding='utf8')
            io.require(proc.returncode==0 and f'applied {len(writes)} scheduled entity-field writes;'in proc.stdout,
                'Exact applied model-write count required')
            report['model_write_stages'].append(dict(kind=name,mode=flag,writes=len(writes),schedule=stage_schedule,output=pin_demo(destination)))
            current=destination
        report['candidate']=pin_demo(target);report['after_models'],after=typed(target,'after-models.json')
        after_schedule=model_schedule({**before,'matches':[{**r,'resource_id':f'0x{resource_id(PHOENIX):016X}',
            'warning_paths':[PHOENIX+'_c'],'value':f'U64({resource_id(PHOENIX)})'}for r in after['matches']]},parent['local_player'])
        io.require(after_schedule==schedule and len(after['matches'])==len(before['matches']),
            'Exact before/after model assignment/create coverage required')
        io.require(all(r['warning_paths']==[BALKAN+'_c']and r['value']==f'U64({resource_id(BALKAN)})'for r in after['matches']),
            'Every selected typed model reference must bind Balkan')
        packet_rows=[r for r in before['matches']if r['record_kind']=='packet_write']
        keys=[(r['tick'],r['entity_id'],r['field_name'],tuple(r['field_path']))for r in packet_rows]
        maximum=max(f[2]for f in wire.frames(data)if f[2]!=0xffffffff)
        left=audit_fields(tools.tool('demo-writer'),Path(source['path']),out/'original-fields.stderr.log',last=maximum,excluded_keys=keys)
        right=audit_fields(tools.tool('demo-writer'),target,out/'derived-fields.stderr.log',last=maximum,excluded_keys=keys)
        io.require(left==right,'Non-model field values/raw bits differ');report['complementary_field_bits']=left
        report['envelope']=envelope(data,read_demo(target),{r['tick']for r in packet_rows})
        old_events=json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),source['path']],timeout=120))
        new_events=json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),str(target)],timeout=120))
        io.require(old_events==new_events,'Entity lifecycle events differ')
        report.update(entity_lifecycle_events=len(old_events),all_animation_and_input_field_bits_preserved=True,
            all_event_and_packet_timing_preserved=True,model_only_change_verified=True,model_substitutions=len(schedule['writes']),status='MODEL_ONLY_DERIVED',
            limitations='Derived from a genuine recording by exact typed player-model substitutions at original packets/checkpoint creates. Physical bone order and bind transforms differ. Current native graph/resource/pose compatibility and separate seam calibration remain required; this is never an untouched genuine recording.')
        tools.check_unchanged();io.require(pin_demo(source['path'])==source and io.pin(args.parent_control)==parent_ref and
            io.pin(args.writer)==writer,'Derivation inputs changed');save()
    except Exception as error:report.update(status='failed',error=str(error));save();raise
    print(io.pin(out/'result.json'));print(report['candidate']);return 0


if __name__=='__main__':raise SystemExit(main())
