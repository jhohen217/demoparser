"""One complete source-intent pass per admitted single-life pawn, one DEM write.

Multi-life/opening-unknown actors remain explicit exclusions. Existing body
clips, times, topology/common fields and opaque tails remain input, not rebuilt.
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

from . import build_full_living_body_aim_pilot_v1 as B
from .numeric_report_io_v1 import document
from .generated_schedule_io_v1 import pin_schedule


def selected_episode(entry):
    if not entry['source_phase_complete']:raise ValueError('Source current phase gap')
    lives=entry['living_episodes']
    if len(lives)!=1 or lives[0]['already_alive_at_demo_opening']:
        raise ValueError('Explicit graph/node initialization required for opening or multiple lives')
    return lives[0]['first'],lives[0]['last']


def construct(row,action,model,mapping,context,state,cache_id):
    tick=int(row['tick']);B.io.require(int(row['life_state'])==0,'Living row required')
    B.io.require(action['current_phase_available'],'Source current phase gap')
    top=bytes.fromhex(row['topology_hex']);payload=bytes(int(row['b'+str(i)])for i in range(int(row['payload_len'])))
    decoded=B.decode(top,payload,context);fields={r['name']:r['raw']for r in decoded['payload']['fields']}
    header=fields['header']
    if header!=state.get('header'):
        B.io.require('header'not in state or header>state['header'],'Source body header went backward')
        state['values']=model.advance(tick,pawn_wire=model.context.pawn_wire,weapon=action['weapon'],
            kind=action['kind'],phase=action['phase'],samples=[
                (mapping.resource_name(fields[f"task{t['index']}.sample.resource_index"],context['recipe_version']),
                 fields[f"task{t['index']}.sample.normalized_time_raw16"])for t in decoded['tasks']if t['type_id']==1])
        state['header']=header;state['updates']=state.get('updates',0)+1
    result=B.build(top,payload,context,dict(state['values']['fields'],**{'member70.raw6':cache_id}))
    return dict(tick=tick,slot=int(row['slot']),topology=top,payload=result['payload'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    B.fresh_directory(a.out);pr,plan=B.io.document(a.plan);B.io.require(plan['schema']=='single-life-body-cohort-plan.v1','Explicit cohort plan required')
    ar,admission=B.io.document(plan['admission']['path']);B.io.require(ar==plan['admission'],'Admission changed')
    sr,signals=B.io.document(admission['signals']['path']);B.io.require(sr==admission['signals'],'Original source signals changed')
    base_ref,base=B.io.document(plan['reference_plan']['path']);B.io.require(base_ref==plan['reference_plan'],'Reference plan changed')
    reference,previous=B.io.document(plan['reference_result']['path']);B.io.require(reference==plan['reference_result'],'Reference result changed')
    source=Path(plan['source']['path']);B.io.require(B.pin_demo(source)==plan['source']==base['source'],'Source changed')
    _,q=B.io.document(base['overlay_qualification']['path']);B.io.require(B.io.pin(base['overlay_qualification']['path'])==base['overlay_qualification'],'Overlay qualification changed')
    catref,cat=B.io.document(q['catalog']['path']);rr,rules=B.io.document(q['deploy_rules']['path']);clips={}
    B.io.require(catref==q['catalog']and rr==q['deploy_rules'],'Clip/deployment metadata changed')
    for ref in cat['batches']:
        actual,value=B.io.document(ref['path']);B.io.require(actual==ref,'Clip metadata changed');clips.update((r['name'],r['metadata'])for r in value['clips'])
    actors=[];excluded=[]
    for entry in admission['actors']:
        try:first,last=selected_episode(entry)
        except ValueError as error:excluded.append(dict(pawn=entry['actor']['pawn'],reason=str(error)));continue
        actors.append((entry,first,last))
    B.io.require([e['actor']['pawn']for e,_,_ in actors]==plan['selected_pawns'],'Declared complete single-life cohort differs')
    B.io.require(sum(e['counts']['living_rows']for e,_,_ in actors)==plan['expected_target_rows'],'Declared source row count differs')
    a.out.mkdir();tools=B.Toolset();mapping=B.ResourceIndexMap.current();contexts=B.AimWeaponContexts.current();expected=[];raw_refs=[];summaries=[]
    current_inputs=plan.get('current_inputs')
    if current_inputs is not None:
        B.io.require(mapping.reference==current_inputs['resource_map']and contexts.profile==current_inputs['weapon_contexts'],
                     'Selected current mapping/context inputs differ')
        B.io.require(all(B.io.pin(r['path'])==r for r in current_inputs.values()),'Current qualification input changed')
    cid=B.class_id(source.read_bytes(),'CCSPlayerPawn')
    for entry,first,last in actors:
        actor=entry['actor'];pawn=actor['pawn'];wire=actor['pawn_wire'];ref,actions=B.io.document(entry['actions']['path'])
        B.io.require(ref==entry['actions']and actions['actor']==actor,'Source action binding differs')
        model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=wire,interval=base['interval'],settings=q['settings'],**base['initial'])
        raw=a.out/f'temporary-{pawn}.csv';subprocess.run([str(tools.tool('demo-writer')),'pose',str(source),'--entity',str(pawn),'--from',str(first),'--to',str(last),'--output',str(raw)],check=True,capture_output=True,timeout=120)
        state={};index=0;digest=hashlib.sha256();count=0
        with raw.open(newline='')as stream:
            for row in csv.DictReader(stream):
                tick=int(row['tick']);B.io.require(first<=tick<=last,'Row outside complete life')
                while index+1<len(actions['changes'])and actions['changes'][index+1]['tick']<=tick:index+=1
                value=construct(row,actions['changes'][index],model,mapping,base['source_context'],state,base['cache_id'])
                B.io.require(len(value['payload'])<=512,'Bounded current task vector required')
                digest.update(struct.pack('<iI',tick,len(value['payload']))+value['topology']+value['payload'])
                expected.append(dict(pawn=pawn,serial=wire>>14,**value));count+=1
        B.io.require(count==entry['counts']['living_rows'],'Complete observed source life required')
        if pawn==base['actor']['index']:B.io.require(digest.hexdigest().upper()==previous['target_digest'],'Full previous pawn payloads changed')
        summaries.append(dict(actor=actor,first=first,last=last,rows=count,updates=state['updates'],target_digest=digest.hexdigest().upper(),actions=ref))
        raw_refs.append(B.io.pin(raw));print('constructed',pawn,count,flush=True)
    expected.sort(key=lambda r:(r['tick'],r['pawn']));schedule=a.out/'schedule.json';writes=0
    with schedule.open('w',encoding='utf8')as stream:
        stream.write('{"writes":[')
        for row in expected:
            additions=[([9,35],'i32',base['target_version']),([9,33],'u32',len(row['payload']))]
            additions.extend(([9,33,i],'u32',v)for i,v in enumerate(row['payload']))
            for path,kind,value in additions:
                if writes:stream.write(',')
                json.dump(dict(tick=row['tick'],entity_index=row['pawn'],class_id=cid,serial=row['serial'],field_path=path,value=dict(type=kind,value=value)),stream,separators=(',',':'));writes+=1
        stream.write(']}\n')
    writer=plan.get('writer',base['writer'])
    candidate=a.out/'candidate.dem';wr=B.io.pin(writer['path']);B.io.require(wr==writer,'Writer changed')
    result=subprocess.run([wr['path'],'--replace-existing-delta-writes','--allow-create-writes',str(source),str(schedule),str(candidate)],capture_output=True,text=True,timeout=180)
    (a.out/'scheduler.log').write_text(result.stdout+result.stderr,encoding='utf8');B.io.require(result.returncode==0,'Scheduling failed')
    query=a.out/'temporary-query.json'
    for offset in range(0,len(expected),512):
        batch=expected[offset:offset+512];query.write_text(json.dumps(dict(queries=[dict(tick=r['tick'],entity_id=r['pawn'],class_id=cid,serial=r['serial'],field_paths=[[9,35],[9,34],[9,33],[9,32,r['slot'],0]]+[[9,33,i]for i in range(len(r['payload']))])for r in batch])),encoding='utf8')
        resident=collections.defaultdict(dict)
        blob=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(candidate),str(query)],timeout=120)
        B.io.require(len(blob)<32*1024**2,'Bounded resident cohort audit required')
        for r in json.loads(blob):
            resident[r['tick'],r['entity_id']][tuple(r['field_path'])]=r['value']
        for r in batch:
            found=resident[r['tick'],r['pawn']]
            B.io.require(found[9,35]==f"I32({base['target_version']})"and found[9,34]==f"U32({r['slot']})"and found[9,33]==f"U32({len(r['payload'])})"and bytes(json.loads(found[9,32,r['slot'],0][7:-1]))==r['topology']and bytes(int(found[9,33,i][4:-1])for i in range(len(r['payload'])))==r['payload'],'Resident target mismatch')
        if offset%2048==0:print('resident verified',min(offset+512,len(expected)),flush=True)
    before=list(B.wire.frames(source.read_bytes()));after=list(B.wire.frames(candidate.read_bytes()))
    B.io.require(len(before)==len(after)and all((x[1]&~64,x[2])==(y[1]&~64,y[2])for x,y in zip(before,after)),'Packet order/clocks changed')
    changed=[i for i,(x,y)in enumerate(zip(before,after))if x[4]!=y[4]]
    B.io.require(changed and all(before[i][1]&~64 in (7,13)and any(first<=before[i][2]<=last for _,first,last in actors)for i in changed),'Changes outside admitted entity/checkpoint intervals')
    events=B.event_rows(source);B.io.require(events==B.event_rows(candidate),'Events changed')
    scopes=[(e['actor']['pawn'],first,last)for e,first,last in actors]
    bits=B.bit_audit(tools.tool('demo-writer'),source,a.out/'bits-source.stderr.log',last=plan['last_tick'],targets=scopes)
    B.io.require(bits==B.bit_audit(tools.tool('demo-writer'),candidate,a.out/'bits-target.stderr.log',last=plan['last_tick'],targets=scopes),'Non-target fields or wire bits changed')
    for command,extra in [('verify',[]),('roundtrip',['--limit','100000000','--include-full-packets'])]:
        done=subprocess.run([str(tools.tool('demo-writer')),command,*extra,str(candidate)],capture_output=True,text=True,timeout=180)
        (a.out/(command+'.log')).write_text(done.stdout+done.stderr,encoding='utf8');B.io.require(done.returncode==0,'Structural gate failed')
    tools.check_unchanged();contexts.check_unchanged();B.io.require(B.pin_demo(source)==plan['source']and B.io.pin(a.plan)==pr,'Source/plan changed')
    raw_refs.append(B.io.pin(query))
    for ref in raw_refs:
        B.io.ordinary_path(ref['path'],(B.io.SCRATCH,))
        subprocess.run(['powershell.exe','-NoProfile','-Command',"$ErrorActionPreference='Stop'; $p=$env:COHORT_TEMP; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop"],env={**os.environ,'COHORT_TEMP':ref['path']},capture_output=True,check=True)
    report=dict(schema='single-life-body-cohort-result.v1',producer=B.io.pin(__file__),plan=pr,source=plan['source'],candidate=B.pin_demo(candidate),class_id=cid,actors=summaries,excluded=excluded,target_rows=len(expected),scheduled_writes=writes,schedule=pin_schedule(schedule),writer=wr,toolset=tools.receipt(),current_resource_map=mapping.reference,current_weapon_contexts=contexts.receipt(),current_qualification_inputs=current_inputs,unchanged_non_target_fields_and_wire_bits=bits,events_preserved=len(events),changed_packet_kinds=dict(collections.Counter(before[i][1]&~64 for i in changed)),retired_raw_exports_and_query=raw_refs,native_validation_pending=True,conversion_qualified=False,promoted=False)
    f=a.out/'result.json';f.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8');print(B.io.pin(f));print(report['candidate'])
    return 0


if __name__=='__main__':raise SystemExit(main())
