"""Actual CPU preservation producer for a new six-stage candidate versus 8D278.

Retain raw exporter transcripts. Only current-slot-stream pawn recipe paths
58/59/60 in1549..2547 are excluded from the complete nonrecipe field comparison.
No new native capture, image, state patch or acceptance is performed.
"""
from pathlib import Path
import argparse, hashlib, importlib.util, json, re, subprocess, sys
ROOT=Path('C:/demoparser/DemoWriter')
BASE=ROOT/'.scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem'
BASE_SHA='8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893'
SOURCE=Path('D:/December24/1-000c7846-8d63-4884-9805-223186f7018d_r19.dem')
SOURCE_SHA='94E1E6E920A6658D4CE88009C232E0DB86CDFC8845D40CFDA7958EA0FAB3BBDD'
WRITER=ROOT/'.scratch/current-slotpool-target/release/demo-writer.exe'
WRITER_SHA='9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA'
INSPECTOR=ROOT/'target/release/inspect-entity-events.exe'
INSPECTOR_SHA='F5254DF33648EF1A362CB859C97483F88FF8F026812AF669184F82AFD18B4D8A'
RAW=ROOT/'reports/build-transition-14188-20261001/awp-sequence-one-field-ab-v2-audit-v1/audit_raw_frame_message_delta.py'
RAW_SHA='55B8075E6010CB89AE4B714C301D4DDD8709C6448D062E724D078A829569222C'
DEPENDENCIES=[RAW,ROOT/'src/bin/restore-pose.rs',ROOT/'src/boundary.rs',ROOT/'src/lib.rs',ROOT/'tools/audit_restore_events.py',ROOT/'tools/audit_restore_motion_unchanged.py',ROOT/'tools/compile_weapon_presentation_writes.py',ROOT/'tools/ag2_reenact_pilot/audit_inventory_field_stream_preservation_v1.py',ROOT/'tools/ag2_reenact_pilot/audit_ag2_vector_bounds.py']
PAWNS={95,143,152,177,211,213,298,302,326,381}
ROW=re.compile(r'^\s+entity\s+(\d+)\s+(.+?)\s+path\s+(\[[^\]]*\])\s+bits\s+(\S+)\s*$')
TICK=re.compile(r'^\s+tick\s+(-?\d+)\s*$')
COUNT=re.compile(r'^(\d+) field writes\s*$')

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(Path(p).resolve()),'sha256':sha(p),'bytes':Path(p).stat().st_size}
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def write(p,value):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(value,f,indent=2);f.write('\n')
def allowed_recipe(tick,entity,head,path):
    if entity not in PAWNS or not 1549<=tick<=2547:return False
    # Unnamed vector count rows get their semantics from these exact paths;
    # named rows must still be the existing player body serialization domain.
    if not (head.startswith('CCSPlayerPawn.CBodyComponentBaseAnimGraph.') or head.startswith('<vector length> ')):return False
    return path in ([12,58],[12,59],[12,60]) or (len(path)==4 and path[:2]==[12,58] and type(path[2]) is int and path[2]>=0 and path[3]==0) or (len(path)==3 and path[:2]==[12,59] and type(path[2]) is int and path[2]>=0)
def fields_digest(path):
    tick=None;count=0;declared=None;kept=0;excluded=0;state=hashlib.sha256();excluded_hash=hashlib.sha256()
    with Path(path).open(encoding='utf-8') as f:
        for line in f:
            c=COUNT.match(line)
            if c:require(declared is None,'Duplicate exporter count');declared=int(c[1]);continue
            t=TICK.match(line)
            if t:tick=int(t[1]);continue
            r=ROW.match(line)
            if not r:continue
            require(tick is not None,'Field row before tick');entity=int(r[1]);head=r[2].strip();field_path=json.loads(r[3]);bits=r[4]
            require(re.fullmatch(r'\d+:[0-9a-fA-F]*',bits),'Unqualified raw field bit encoding')
            record=json.dumps([tick,entity,head,field_path,bits],separators=(',',':')).encode()+b'\n';count+=1
            if allowed_recipe(tick,entity,head,field_path):excluded+=1;excluded_hash.update(record)
            else:kept+=1;state.update(record)
    require(declared is not None and count==declared,'Exporter row completeness differs')
    return {'all_field_writes':count,'nonrecipe_writes':kept,'nonrecipe_sha256':state.hexdigest().upper(),'declared_recipe_writes':excluded,'declared_recipe_sha256':excluded_hash.hexdigest().upper()}
def packet_envelope(buf,m):
    """Preserve every encoded protobuf field except the single packet data field."""
    pos=0;kept=[];data_count=0
    while pos<len(buf):
        start=pos;key,pos=m.varint(buf,pos);field=key>>3;wire=key&7
        require(field>0,'Invalid protobuf field')
        if wire==0:_,pos=m.varint(buf,pos)
        elif wire==1:pos+=8
        elif wire==2:
            n,pos=m.varint(buf,pos);pos+=n
        elif wire==5:pos+=4
        else:raise ValueError('Unsupported packet envelope wire type')
        require(pos<=len(buf),'Truncated packet envelope')
        if field==3:
            require(wire==2,'Packet data has wrong wire type');data_count+=1;kept.append(None)
        else:kept.append(buf[start:pos])
    require(data_count==1,'Packet data multiplicity differs');return kept
def raw_messages(base,candidate):
    require(sha(RAW)==RAW_SHA,'Original frame/message parser changed');m=load(RAW,'cumulative_raw_message_parser')
    a=Path(base).read_bytes();b=Path(candidate).read_bytes();x=m.scan_frames(a);y=m.scan_frames(b)
    require(len(x)==len(y),'Outer frame count changed');changed=[];checks=[]
    require(a[:8]==b[:8],'Demo magic changed')
    # Current writer remaps both header pointers to their same original frame.
    for at in (8,12):
        resolved=[]
        for data,rows in ((a,x),(b,y)):
            offset=int.from_bytes(data[at:at+4],'little')
            if offset==0:resolved.append(None);continue
            found=[r for r in rows if r['start']==offset]
            require(len(found)==1,'Preamble pointer is not an actual frame')
            r=found[0];resolved.append((r['index'],r['cmd'],r['tick'],r['raw']))
        require(resolved[0]==resolved[1],'Preamble pointer target identity/bytes changed')
    for left,right in zip(x,y):
        require((left['index'],left['cmd'],left['tick'],left['compressed'])==(right['index'],right['cmd'],right['tick'],right['compressed']),'Outer frame identity/order/compression changed')
        if left['raw']==right['raw']:continue
        tick=left['tick'];require(1549<=tick<=2547,'Outer frame changed outside cumulative recipe interval')
        require(left['cmd']==7 and not left['compressed'],'Changed frame is not qualified uncompressed DEM_Packet')
        require(packet_envelope(left['payload_bytes'],m)==packet_envelope(right['payload_bytes'],m),'Non-data packet envelope bytes/order changed')
        lm=m.netmessages(left['payload_bytes']);rm=m.netmessages(right['payload_bytes'])
        require([t for t,p in lm]==[t for t,p in rm],'Network message type order changed')
        require([(t,p) for t,p in lm if t!=55]==[(t,p) for t,p in rm if t!=55],'Nonentity network payload/order changed')
        require(sum(t==55 for t,p in lm)==sum(t==55 for t,p in rm)==1,'Entity-message multiplicity changed')
        changed.append(tick);checks.append({'frame_index':left['index'],'tick':tick,'messages':len(lm),'nonentity_messages_byte_identical':True,'nondata_packet_envelope_byte_identical':True})
    return {'outer_frames':len(x),'changed_outer_frame_ticks':changed,'changed_frames':checks,'all_other_outer_frames_byte_identical':True,'all_nonentity_network_messages_byte_identical':True,'preamble_changed_byte_offsets':[i for i in range(16) if a[i]!=b[i]]}
def run(argv,out,label):
    raw=out/(label+'.stdout.raw');err=out/(label+'.stderr.raw');receipt=out/(label+'-invocation.json')
    with raw.open('xb') as f,err.open('xb') as e:
        done=subprocess.run([str(x) for x in argv],cwd=str(ROOT),stdout=f,stderr=e,timeout=900)
    write(receipt,{'argv':[str(x) for x in argv],'returncode':done.returncode,'stdout':pin(raw),'stderr':pin(err),'native_execution':False})
    require(done.returncode==0,'CPU producer failed: '+label);return raw
def produce(candidate,out):
    candidate=Path(candidate).resolve();out=Path(out)
    require(candidate.is_relative_to(ROOT) and candidate.is_file() and candidate.suffix.lower()=='.dem','Actual workspace candidate required')
    require(out.resolve()==out and out.parent==ROOT/'.scratch' and not out.exists(),'Fresh direct-child C scratch output required')
    require(not any(p.exists() and p.stat().st_file_attributes&0x400 for p in [candidate,*candidate.parents,out.parent,*out.parent.parents]),'Reparse ancestry refused')
    for p,h in ((BASE,BASE_SHA),(SOURCE,SOURCE_SHA),(WRITER,WRITER_SHA),(INSPECTOR,INSPECTOR_SHA)):require(sha(p)==h,'Pinned preservation input changed')
    input_pins={str(p.resolve()):sha(p) for p in (BASE,SOURCE,WRITER,INSPECTOR,candidate,Path(__file__),*DEPENDENCIES)};out.mkdir()
    logs={}
    for role,demo in [('base',BASE),('candidate',candidate)]:
        logs[role]=run([WRITER,'fields',demo,'--entity=-1','--from','0','--to','10000000','--raw'],out,role+'-all-fields')
    left=fields_digest(logs['base']);right=fields_digest(logs['candidate'])
    require((left['nonrecipe_writes'],left['nonrecipe_sha256'])==(right['nonrecipe_writes'],right['nonrecipe_sha256']),'Complete nonrecipe entity field stream changed')
    event_logs=[run([INSPECTOR,demo],out,role+'-entity-lifetimes') for role,demo in [('base',BASE),('candidate',candidate)]]
    require(json.loads(event_logs[0].read_text())==json.loads(event_logs[1].read_text()),'Entity class/serial/create/delete lifecycle changed')
    frames=raw_messages(BASE,candidate)
    record={'schema':'cumulative-graft-nonrecipe-preservation.v2','base_sha256':BASE_SHA,'candidate_sha256':sha(candidate),'all_nonrecipe_entity_fields_byte_identical':True,'all_nonentity_network_messages_byte_identical':True,'only_recipe_fields_changed':True,'entity_lifecycles_equal':True,'base_field_counts':left,'candidate_field_counts':right,**frames,'pins':input_pins,'field_exports':{k:pin(v) for k,v in logs.items()},'native_acceptance':False,'allowed_fields':{'actors':sorted(PAWNS),'ticks':[1549,2547],'slot_table_parent':[12,58],'dynamic_parent':[12,59],'active_slot':[12,60],'emit_version':False,'emit_context':False},'scope':'Complete raw decoded field-bit/write-order and nonentity packet-byte preservation against original8D278; native animation/visibility not measured.'}
    write(out/'outside-recipe-fields.json',record)
    requests=[('events',[sys.executable,ROOT/'tools/audit_restore_events.py',SOURCE,candidate,'--output-dir',out/'events','--writer',WRITER,'--entity-events',INSPECTOR]),('motion',[sys.executable,ROOT/'tools/audit_restore_motion_unchanged.py',BASE,candidate,out/'motion.json','--writer',WRITER]),('inventory',[sys.executable,ROOT/'tools/ag2_reenact_pilot/audit_inventory_field_stream_preservation_v1.py',BASE,candidate,out/'inventory.json','--writer',WRITER]),('vectors',[sys.executable,ROOT/'tools/ag2_reenact_pilot/audit_ag2_vector_bounds.py',candidate,'--output',out/'vectors.json','--writer',WRITER])]
    for label,argv in requests:run(argv,out,label)
    e=json.loads((out/'events/report.json').read_text());g=e['game_events']
    require([g[k] for k in ('source_count','target_count','exact_tick_payload_matches','missing_or_changed','added_or_changed','same_payload_shifted')]==[859,859,859,0,0,0],'859-event preservation gate failed')
    motion=json.loads((out/'motion.json').read_text());require(motion['pass'] is True and motion['total_reference_writes']==201672,'201672 motion-write preservation gate failed')
    require(not e['action_state_checks']['mismatches'] and all(not x['different_intervals'] for x in e['held_weapon_timeline'].values()),'Source action/held-weapon timeline changed')
    inv=json.loads((out/'inventory.json').read_text());vec=json.loads((out/'vectors.json').read_text())
    require(inv['pass'] is True and vec['pass'] is True and len(vec['pawns'])==10 and all(not x['violations'] for x in vec['pawns']),'Inventory/vector preservation failed')
    require(all(sha(Path(p))==h for p,h in input_pins.items()),'An input changed during CPU audit')
    summary={'schema':'cumulative-attachment-preservation-producer.v2','candidate':pin(candidate),'base':pin(BASE),'source_pins':input_pins,'reports':{k:pin(p) for k,p in [('events',out/'events/report.json'),('motion',out/'motion.json'),('inventory',out/'inventory.json'),('vectors',out/'vectors.json'),('outside_recipe_fields',out/'outside-recipe-fields.json')]},'native_execution':False,'acceptance':False}
    write(out/'report.json',summary);return summary
def main():
    p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();print(json.dumps(produce(a.candidate,a.out)))
if __name__=='__main__':main()
