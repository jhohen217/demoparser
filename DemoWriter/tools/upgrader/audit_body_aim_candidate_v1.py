"""Complete resident target and complementary wire checks for body builders."""
import collections
import json
import subprocess
from . import build_full_living_body_aim_pilot_v1 as B


def audit(tools,source,candidate,expected,*,class_id,target_version,scopes,last_tick,out):
    query=out/'temporary-target-query.json'
    for offset in range(0,len(expected),512):
        batch=expected[offset:offset+512]
        query.write_text(json.dumps(dict(queries=[dict(tick=r['tick'],entity_id=r['pawn'],class_id=class_id,
            serial=r['serial'],field_paths=[[9,35],[9,34],[9,33],[9,32,r['slot'],0]]+
                [[9,33,i]for i in range(len(r['payload']))])for r in batch])),encoding='utf8')
        blob=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(candidate),str(query)],timeout=120)
        B.io.require(len(blob)<32*1024**2,'Bounded resident target audit required');resident=collections.defaultdict(dict)
        for row in json.loads(blob):resident[row['tick'],row['entity_id']][tuple(row['field_path'])]=row['value']
        for row in batch:
            got=resident[row['tick'],row['pawn']]
            version=row.get('version',target_version)
            B.io.require(got[9,35]==f'I32({version})'and got[9,34]==f"U32({row['slot']})"and
                got[9,33]==f"U32({len(row['payload'])})"and bytes(json.loads(got[9,32,row['slot'],0][7:-1]))==row['topology']and
                bytes(int(got[9,33,i][4:-1])for i in range(len(row['payload'])))==row['payload'],'Resident target differs')
        print('resident history verified',min(offset+512,len(expected)),flush=True)
    before=list(B.wire.frames(source.read_bytes()));after=list(B.wire.frames(candidate.read_bytes()))
    B.io.require(len(before)==len(after)and all((x[1]&~64,x[2])==(y[1]&~64,y[2])for x,y in zip(before,after)),
                 'Packet order or clocks changed')
    changed=[i for i,(x,y)in enumerate(zip(before,after))if x[4]!=y[4]]
    B.io.require(changed and all(before[i][1]&~64 in(7,13)and any(first<=before[i][2]<=last for _,first,last in scopes)for i in changed),
                 'Changed packets outside explicit living scopes')
    events=B.event_rows(source);B.io.require(events==B.event_rows(candidate),'Events changed')
    bits=B.bit_audit(tools.tool('demo-writer'),source,out/'bits-source.stderr.log',last=last_tick,targets=scopes)
    B.io.require(bits==B.bit_audit(tools.tool('demo-writer'),candidate,out/'bits-target.stderr.log',last=last_tick,targets=scopes),
                 'Complementary wire fields/bits changed')
    for command,extra in [('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])]:
        done=subprocess.run([str(tools.tool('demo-writer')),command,*extra,str(candidate)],capture_output=True,text=True,timeout=180)
        (out/(command+'.log')).write_text(done.stdout+done.stderr,encoding='utf8')
        B.io.require(done.returncode==0,'Structural gate failed: '+command)
    return dict(all_target_bytes_slots_topologies_resident_verified=True,events_preserved=len(events),
        unchanged_non_target_fields_and_wire_bits=bits,changed_packet_kinds=dict(collections.Counter(before[i][1]&~64 for i in changed)),
        temporary_query=B.io.pin(query))
