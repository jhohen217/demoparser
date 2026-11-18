"""Audit genuine serialized Aim history and direct crouch, not console intent."""
import argparse
import bisect
import collections
import csv
import hashlib
import json
from pathlib import Path
import subprocess
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_toolset_v1 import Toolset
from ..demo_file_io_v1 import pin_demo
from ..audit_external_player_state_v1 import class_id
from ..extract_legacy_action_intents_v1 import wire,payload,one_field
from ..animtask_context_codec_2000943_v1 import decode,encode_fields
from ..source_aim_values_v1 import quantized_unit


def main():
    p=argparse.ArgumentParser(allow_abbrev=False);p.add_argument('--recording',type=Path,required=True)
    p.add_argument('--native',type=Path,required=True);p.add_argument('--csv',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    rr,recording=io.document(a.recording);nr,native=io.document(a.native)
    for r in(recording,native):
        io.require(r['state']=='observations_collected'and r['owned_process_closed']and r['process_exit_code']==0 and r['runtime_unchanged'],'Closed unchanged successful native inputs required')
    io.require(recording['sources_unchanged']and recording['aim_lifecycle_control']['settings_restored'],'Genuine control restoration required')
    source=recording['recorded_demo'];io.require(pin_demo(source['path'])==source==native['demo'],'Same genuine demo required')
    row=native['samples'][0];io.require(row['actual_paused_console_label']==1000 and not row['errors']and not row['scene_errors'],'Current observed living source point required')
    actor=row['actors'][0];context=dict(actor['task_serialization_context'])
    context.update(resource_count=context['resource_vector_candidate']['count'],mask_count=context['mask_vector_candidate']['count'])
    io.require(context['recipe_version']==65539 and context['resource_count']==1041 and context['mask_count']==12,'Fresh genuine context required')
    origin=None;clocks={};net_packets=0
    for frame in wire.frames(Path(source['path']).read_bytes()):
        kind=frame[1]&~64
        if kind==1:
            header={n:v for n,_,v,_ in wire.fields(payload(frame))}
            io.require((header.get(2),header.get(5),header.get(13))==(14198,b'de_nuke',10955),'Actual latest genuine header required');origin=header[15]
        if kind not in(7,13):continue
        packet=one_field(payload(frame),2)if kind==13 else payload(frame)
        ticks=[v for m,b,_,_ in wire.messages(one_field(packet,3))if m==4 for n,wt,v,_ in wire.fields(b)if n==1 and wt==0]
        io.require(len(ticks)==1 and origin is not None and ticks[0]==origin+frame[2],'Actual source NET clock/origin differs')
        net_packets+=1
        if frame[2]>0:clocks[frame[2]]=ticks[0]
    csv_ref=io.pin(a.csv)
    with a.csv.open(newline='')as f:rows=list(csv.DictReader(f))
    tools=Toolset();cid=class_id(Path(source['path']).read_bytes(),'CCSPlayerPawn');local=recording['local_player']
    io.require(cid==45 and local['pawn_index']==421,'Explicit source class/generation differs')
    query=a.out.with_name(a.out.stem+'.temporary-query.json')
    query.write_text(json.dumps(dict(queries=[dict(tick=int(r['tick']),entity_id=421,class_id=cid,
        serial=local['pawn_wire_handle']>>14,field_paths=[[9,35],[92,9]])for r in rows])),encoding='utf8')
    raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(query)],timeout=120)
    io.require(len(raw)<4*1024**2,'Bounded scalar audit required');values=collections.defaultdict(dict)
    for v in json.loads(raw):values[v['tick']][tuple(v['field_path'])]=v['value']
    counts=collections.Counter();phases={};aim_rows=[];mis=[];digest=hashlib.sha256()
    for r in rows:
        tick=int(r['tick']);version=values[tick][9,35];counts['resident_version_'+version]+=1
        if version!='I32(65539)':continue
        top=bytes.fromhex(r['topology_hex']);body=bytes(int(r['b'+str(i)])for i in range(int(r['payload_len'])))
        d=decode(top,body,context)
        io.require(encode_fields(d['topology'])==top and encode_fields(d['payload'])==body,'Every serialized byte must roundtrip')
        digest.update(tick.to_bytes(4,'little')+top+body);counts['roundtrip_rows']+=1
        fs={f['name'].split('.aim.')[1]:f['raw']for f in d['payload']['fields']if '.aim.'in f['name']}
        if not fs:counts['no_aim_task']+=1;continue
        io.require(len(fs)==14,'Exactly one complete high-version Aim task required')
        counts['aim_rows']+=1;aim_rows.append(dict(tick=tick,fields=fs,life_state=r['life_state'],weapon_wire=r['active_weapon_handle']))
        duck=values[tick][92,9]
        if duck.startswith('F32('):
            f=float(duck[4:-1]);expected=quantized_unit(f,8);counts['source_crouch_rows']+=1
            if 0<f<1:counts['intermediate_crouch_rows']+=1
            if fs['member88.raw8']!=expected:mis.append(dict(tick=tick,duck=f,expected=expected,actual=fs['member88.raw8']))
    io.require(not mis,'Direct crouch field mismatch: '+str(mis[:5]))
    labels=[r['tick']for r in aim_rows]
    for phase in recording['aim_lifecycle_control']['phases']:
        observed=phase['observation'];label=observed['before_clock']['tick_candidate']-origin
        i=bisect.bisect_right(labels,label)-1;io.require(i>=0,'Observed phase has no preceding source Aim row')
        sample=aim_rows[i];io.require(0<=label-sample['tick']<=2,'Phase source join is too sparse')
        phases[phase['name']]=dict(native_clock_candidate=observed['before_clock']['tick_candidate'],
            aligned_source_label_candidate=label,source_tick=sample['tick'],fields=sample['fields'],
            native_item=observed['weapon_identity']['values']['m_iItemDefinitionIndex'],
            pawn_wire=observed['local']['pawn_wire_handle'],graph_iteration=observed['animation']['pawn']['m_nServerGraphInstanceIteration'])
    for boundary in('restart','death'):
        before=phases['before_'+boundary+'_knife_stripped'];after=phases['after_restart_knife'if boundary=='restart'else'after_respawn_knife']
        io.require(before['native_item']==after['native_item']==42 and before['pawn_wire']==after['pawn_wire']and
            before['fields']['member97.raw3']==after['fields']['member97.raw3']==1 and
            before['fields']['member98.raw5']==after['fields']['member98.raw5']==13,'Observed same-generation inherited knife subtype did not carry')
    tools.check_unchanged();io.require(pin_demo(source['path'])==source and io.pin(a.csv)==csv_ref,'Genuine inputs changed')
    result=dict(schema='genuine-aim-lifecycle-source-audit.2000945.v1',producer=io.pin(__file__),recording=rr,native_context=nr,
        demo=source,raw_csv=csv_ref,temporary_query=io.pin(query),class_id=cid,net_clock_origin=origin,
        net_packets=net_packets,source_packet_labels=len(clocks),counts=dict(counts),source_payload_digest=digest.hexdigest().upper(),
        phases=phases,crouch_mismatches=mis,same_generation_knife_subtype_carry_across_restart_and_respawn=True,
        limitations=['This records observable type13carry after AWP and through default pistol/knife states on one same-generation CT pawn. It does not prove all private node initialization or graph allocation cases.',
            'Native local clock to source phase joins remain labelled candidates; the source NET clock/origin and serialized fields are exact. Settled observations are joined within two source labels.',
            'Opening inactive pawn state is not used as an initialization control. Source-only clip/time generation, all-action accuracy/seams and full conversion remain unqualified.'],
        conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),counts=dict(counts),carry=True)))


if __name__=='__main__':main()
