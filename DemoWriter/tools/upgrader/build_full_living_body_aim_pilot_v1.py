"""Emit one continuous living-pawn Aim diagnostic with complete offline audits.

Existing clips/times/topology/common fields stay inputs. Dead/version0 and
other graph-allocation policies are not admitted by this one-episode pilot.
"""
import argparse
import collections
import csv
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .body_aim_event_inputs_v1 import AimEventInputs
from .aim_weapon_context_2000943_v1 import AimWeaponContexts
from .source_body_aim_values_v1 import SourceBodyAimValues
from .task_resource_index_map_v1 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode
from .aim_payload_builder_2000943_v1 import build
from .external_cs2_upgrader_v1 import wire,event_rows
from .audit_external_player_state_v1 import class_id
from .audit_body_aim_wire_bits_v1 import audit as bit_audit


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    fresh_directory(a.out);a.out.mkdir();pr,plan=io.document(a.plan)
    io.require(plan['schema']=='full-living-body-aim-pilot-plan.v1','Explicit single-episode diagnostic plan required')
    source=Path(plan['source']['path']);io.require(pin_demo(source)==plan['source'],'Source demo changed')
    ar,actions=io.document(plan['actions']['path']);qr,q=io.document(plan['overlay_qualification']['path'])
    check_ref,check=io.document(plan['scalar_probe']['path']);prefix_ref,prefix=io.document(plan['prior_prefix']['path'])
    witness_ref,_=io.document(plan['cold_start_witness']['path'])
    io.require(ar==plan['actions']and qr==plan['overlay_qualification']and check_ref==plan['scalar_probe']and
               prefix_ref==plan['prior_prefix']and witness_ref==plan['cold_start_witness']and
               check['source']==plan['source']and not check['failures'],'Pinned source construction inputs changed')
    actor=plan['actor'];pawn=actor['index'];wire_handle=actor['wire'];first,last=plan['tick_range']
    io.require(actions['actor']['pawn']==pawn and actions['actor']['pawn_wire']==wire_handle and
               wire_handle&0x3fff==pawn and wire_handle>>14==actor['serial'],'Exact source pawn generation required')
    io.require(class_id(source.read_bytes(),'CCSPlayerPawn')==actor['class_id'],'Target pawn class changed')
    catref,cat=io.document(q['catalog']['path']);rr,rules=io.document(q['deploy_rules']['path']);clips={}
    io.require(catref==q['catalog']and rr==q['deploy_rules'],'Catalog or deployment templates changed')
    for ref in cat['batches']:
        actual,b=io.document(ref['path']);io.require(actual==ref,'Clip metadata changed')
        clips.update((r['name'],r['metadata'])for r in b['clips'])
    mapping=ResourceIndexMap.current();contexts=AimWeaponContexts.current();tools=Toolset()
    model=SourceBodyAimValues(contexts,AimEventInputs(clips,rules),pawn_wire=wire_handle,interval=plan['interval'],
        settings=q['settings'],**plan['initial'])
    raw=a.out/'temporary-body.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',str(source),'--entity',str(pawn),'--from',str(first),
        '--to',str(last),'--output',str(raw)],check=True,capture_output=True,timeout=120)
    prior={r['tick']:r for r in prefix['evidence']if r['tick']<prefix['restore_tick']}
    index=0;last_header=None;digest=hashlib.sha256();counts=collections.Counter();expected=[]
    schedule=a.out/'schedule.json';writes=0
    with raw.open(newline='')as stream,schedule.open('w',encoding='utf8')as target_file:
        target_file.write('{"writes":[')
        for row in csv.DictReader(stream):
            tick=int(row['tick']);io.require(first<=tick<=last and int(row['life_state'])==0,'Continuous living source episode required')
            while index+1<len(actions['changes'])and actions['changes'][index+1]['tick']<=tick:index+=1
            action=actions['changes'][index];io.require(action['current_phase_available'],'Source current phase gap')
            length=int(row['payload_len']);top=bytes.fromhex(row['topology_hex'])
            payload=bytes(int(row['b'+str(i)])for i in range(length));decoded=decode(top,payload,plan['source_context'])
            fields={r['name']:r['raw']for r in decoded['payload']['fields']}
            if fields['header']!=last_header:
                io.require(last_header is None or fields['header']>last_header,'Source body header went backward')
                values=model.advance(tick,pawn_wire=wire_handle,weapon=action['weapon'],kind=action['kind'],phase=action['phase'],
                    samples=[(mapping.resource_name(fields[f"task{t['index']}.sample.resource_index"],plan['source_context']['recipe_version']),
                              fields[f"task{t['index']}.sample.normalized_time_raw16"])for t in decoded['tasks']if t['type_id']==1])
                last_header=fields['header'];counts['updates']+=1
            result=build(top,payload,plan['source_context'],dict(values['fields'],**{'member70.raw6':plan['cache_id']}))
            target=result['payload'];io.require(len(target)<=512 and result['context']['recipe_version']==plan['target_version'],
                                          'Bound current target vector/version required')
            if tick in prior:
                io.require(target.hex()==prior[tick]['target_payload_hex'],'Previously tested prefix changed');counts['prefix_parity']+=1
            digest.update(struct.pack('<iI',tick,len(target))+top+target)
            expected.append(dict(tick=tick,slot=int(row['slot']),topology=top,payload=target))
            additions=[([9,35],'i32',plan['target_version']),([9,33],'u32',len(target))]
            additions.extend(([9,33,i],'u32',value)for i,value in enumerate(target))
            for path,kind,value in additions:
                if writes:target_file.write(',')
                json.dump(dict(tick=tick,entity_index=pawn,class_id=actor['class_id'],serial=actor['serial'],
                    field_path=path,value=dict(type=kind,value=value)),target_file,separators=(',',':'));writes+=1
            counts['rows']+=1
        target_file.write(']}\n')
    io.require(counts['rows']==plan['expected_rows']and digest.hexdigest().upper()==check['target_digest'],
               'Complete scalar/payload construction differs from the reviewed probe')
    candidate=a.out/'candidate.dem';writer_ref=io.pin(plan['writer']['path']);io.require(writer_ref==plan['writer'],'Replacement writer changed')
    done=subprocess.run([writer_ref['path'],'--replace-existing-delta-writes','--allow-create-writes',str(source),str(schedule),str(candidate)],
                        capture_output=True,text=True,timeout=180)
    (a.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');io.require(done.returncode==0,'Scheduling failed')
    for offset in range(0,len(expected),128):
        batch=expected[offset:offset+128];query=a.out/'temporary-query.json'
        query.write_text(json.dumps(dict(queries=[dict(tick=r['tick'],entity_id=pawn,class_id=actor['class_id'],serial=actor['serial'],
            field_paths=[[9,35],[9,34],[9,33],[9,32,r['slot'],0]]+[[9,33,i]for i in range(len(r['payload']))])for r in batch])),encoding='utf8')
        blob=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(candidate),str(query)],timeout=120)
        io.require(len(blob)<16*1024**2,'Bounded resident audit required');resident=collections.defaultdict(dict)
        for row in json.loads(blob):resident[row['tick']][tuple(row['field_path'])]=row['value']
        for r in batch:
            found=resident[r['tick']]
            io.require(found[9,35]==f"I32({plan['target_version']})"and found[9,34]==f"U32({r['slot']})"and
                found[9,33]==f"U32({len(r['payload'])})"and bytes(json.loads(found[9,32,r['slot'],0][7:-1]))==r['topology']and
                bytes(int(found[9,33,i][4:-1])for i in range(len(r['payload'])))==r['payload'], 'Resident payload/slot/topology mismatch')
        if offset%1024==0:print('resident verified',min(offset+128,len(expected)),flush=True)
    before=list(wire.frames(source.read_bytes()));after=list(wire.frames(candidate.read_bytes()))
    io.require(len(before)==len(after)and all((x[1]&~64,x[2])==(y[1]&~64,y[2])for x,y in zip(before,after)),
               'Packet order or clocks changed')
    changed=[i for i,(x,y)in enumerate(zip(before,after))if x[4]!=y[4]]
    io.require(changed and all(before[i][1]&~64 in(7,13)and first<=before[i][2]<=last for i in changed),'Changes outside planned entity packets/checkpoints')
    events_before=event_rows(source);io.require(events_before==event_rows(candidate),'Source events changed')
    bit_before=bit_audit(tools.tool('demo-writer'),source,a.out/'bits-source.stderr.log',pawn=pawn,first=first,last=last)
    bit_after=bit_audit(tools.tool('demo-writer'),candidate,a.out/'bits-target.stderr.log',pawn=pawn,first=first,last=last)
    io.require(bit_before==bit_after,'Non-target field value or wire bits changed')
    for command,extra in [('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])]:
        done=subprocess.run([str(tools.tool('demo-writer')),command,*extra,str(candidate)],capture_output=True,text=True,timeout=180)
        (a.out/(command+'.log')).write_text(done.stdout+done.stderr,encoding='utf8');io.require(done.returncode==0,'Structural gate failed')
    io.require(pin_demo(source)==plan['source']and io.pin(a.plan)==pr,'Inputs changed');tools.check_unchanged();contexts.check_unchanged()
    raw_ref=io.pin(raw);query_ref=io.pin(query)
    for temporary in (raw,query):
        io.ordinary_path(temporary,(io.SCRATCH,))
        subprocess.run(['powershell.exe','-NoProfile','-Command',"$ErrorActionPreference='Stop'; $p=$env:BODY_PILOT_TEMP; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop"],env={**os.environ,'BODY_PILOT_TEMP':str(temporary)},capture_output=True,check=True)
    report=dict(schema='full-living-body-aim-pilot-result.v1',producer=io.pin(__file__),plan=pr,source=plan['source'],candidate=pin_demo(candidate),
        actions=ar,counts=dict(counts),writes=writes,schedule=io.pin(schedule),writer=writer_ref,toolset=tools.receipt(),
        target_digest=digest.hexdigest().upper(),all_target_bytes_slots_topologies_resident_verified=True,
        unchanged_non_target_value_and_wire_bits=bit_before,changed_entity_packets=len(changed),events_preserved=len(events_before),
        matching_checkpoint_creates_patched=True,changed_frame_kinds=dict(collections.Counter(before[i][1]&~64 for i in changed)),
        retired_raw_export=raw_ref,retired_query=query_ref,full_raw_field_dumps_saved=False,restoration_tick=None,
        native_validation_pending=True,conversion_qualified=False,promoted=False)
    p=a.out/'result.json';p.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8');print(io.pin(p));print(report['candidate'])
    return 0


if __name__=='__main__':raise SystemExit(main())
