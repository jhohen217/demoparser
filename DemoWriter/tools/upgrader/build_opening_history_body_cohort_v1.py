"""One conflict-free body pass after independently qualified unknown prefixes.

The plan is fixed before scheduling. This rebuilds scalar Aim fields only;
existing body clip/time/topology/opaque data remain explicit source inputs.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .audit_body_aim_candidate_v1 import audit
from .generated_schedule_io_v1 import pin_schedule
from .qualify_opening_body_history_v1 import metadata,row_inputs
from .source_body_history_admission_v1 import HistoryAdmission


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    B.fresh_directory(a.out);pr,plan=B.io.document(a.plan)
    B.io.require(plan['schema']=='opening-history-body-cohort-plan.v1','Explicit qualified opening-history plan required')
    qr,qualification=B.io.document(plan['qualification']['path'])
    B.io.require(qr==plan['qualification']and qualification['schema']=='opening-body-history-qualification.v1',
                 'Exact opening-history qualification required')
    old_plan_ref,old_plan=B.io.document(qualification['plan']['path'])
    B.io.require(old_plan_ref==qualification['plan'],'Qualification plan changed')
    source=Path(qualification['source']['path']);B.io.require(B.pin_demo(source)==qualification['source'],'Qualified body source changed')
    B.io.require(all(B.io.pin(ref['path'])==ref for ref in qualification['dependencies']+[qualification['producer']]),
                 'Qualified scalar-forgetting implementation changed')
    base,q,clips,rules,refs=metadata(old_plan);mapping=B.ResourceIndexMap.current();contexts=B.AimWeaponContexts.current()
    B.io.require(mapping.reference==qualification['current_resources']and contexts.profile==qualification['current_contexts']['profile'],
                 'Qualified current environment changed')
    B.io.require([e['actor']['pawn']for e in qualification['actors']]==plan['selected_pawns'],'Selected histories differ')
    a.out.mkdir();tools=B.Toolset();expected=[];summaries=[];scopes=[]
    for entry in qualification['actors']:
        actor=entry['actor'];pawn=actor['pawn'];action_ref,actions=B.io.document(entry['actions']['path'])
        B.io.require(action_ref==entry['actions']and B.io.pin(entry['raw_export']['path'])==entry['raw_export'],
                     'Qualified source actions/export changed')
        refs.extend((action_ref,entry['raw_export']))
        model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=actor['pawn_wire'],
            interval=base['interval'],settings=q['settings'],initial_context=contexts.cold_context(),
            initial_hand_enabled=False,initial_action_active=False,initial_recovery_active=False)
        certificate=HistoryAdmission(contexts,interval=base['interval'],settings=q['settings'])
        previous_header=None;action_index=0;count=0;updates=0;digest=hashlib.sha256();ready_tick=None
        with Path(entry['raw_export']['path']).open(newline='')as stream:
            for row in csv.DictReader(stream):
                if row['life_state']!='0':continue
                tick=int(row['tick'])
                if tick<entry['first_modeled_update']:continue
                while action_index+1<len(actions['changes'])and actions['changes'][action_index+1]['tick']<=tick:action_index+=1
                action=actions['changes'][action_index];header,samples,has_aim=row_inputs(row,base['source_context'],mapping)
                B.io.require(has_aim and action['current_phase_available']and
                    (previous_header is None or header>=previous_header),'Continuous qualified published Aim inputs required')
                if header!=previous_header:
                    value=model.advance(tick,pawn_wire=actor['pawn_wire'],weapon=action['weapon'],kind=action['kind'],
                        phase=action['phase'],samples=samples)
                    flags={k:value['event_inputs'][k]for k in ('hand_enabled','action_active','action_ending')}
                    certificate.advance(tick,weapon=action['weapon'],**flags);updates+=1;previous_header=header
                    if certificate.ready and ready_tick is None:
                        ready_tick=tick
                        B.io.require(tick==entry['admitted_emission_start']and certificate.receipt()==entry['warmup_witness']['certificate']
                            and model.snapshot()==entry['warmup_witness']['representative'],'Qualified warmup witness differs')
                if tick<entry['admitted_emission_start']:continue
                B.io.require(certificate.ready,'Uncertain scalar history cannot be emitted')
                topology=bytes.fromhex(row['topology_hex'])
                payload=bytes(int(row['b'+str(i)])for i in range(int(row['payload_len'])))
                result=B.build(topology,payload,base['source_context'],dict(model.last['fields'],**{'member70.raw6':base['cache_id']}))
                target=result['payload'];count+=1
                digest.update(struct.pack('<iI',tick,len(target))+topology+target)
                expected.append(dict(pawn=pawn,serial=actor['pawn_wire']>>14,tick=tick,slot=int(row['slot']),topology=topology,payload=target))
        B.io.require(ready_tick==entry['admitted_emission_start'],'A qualified history witness was not replayed')
        scopes.append((pawn,ready_tick,entry['life']['last']))
        summaries.append(dict(actor=actor,rows=count,updates=updates,first=ready_tick,last=entry['life']['last'],
            target_digest=digest.hexdigest().upper(),actions=action_ref))
        print('constructed admitted opening history',pawn,count,flush=True)
    B.io.require(scopes==[tuple(row)for row in plan['scopes']]and len(expected)==plan['expected_rows'],
                 'Predeclared complete target coverage differs')
    expected.sort(key=lambda row:(row['tick'],row['pawn']));cid=B.class_id(source.read_bytes(),'CCSPlayerPawn')
    schedule=a.out/'schedule.json';writes=0
    with schedule.open('x',encoding='utf8',newline='')as stream:
        stream.write('{"writes":[')
        for row in expected:
            values=[([9,35],'i32',base['target_version']),([9,33],'u32',len(row['payload']))]
            values.extend(([9,33,i],'u32',v)for i,v in enumerate(row['payload']))
            for path,kind,value in values:
                if writes:stream.write(',')
                json.dump(dict(tick=row['tick'],entity_index=row['pawn'],class_id=cid,serial=row['serial'],field_path=path,
                    value=dict(type=kind,value=value)),stream,separators=(',',':'));writes+=1
        stream.write(']}\n')
    writer=B.io.pin(plan['writer']['path']);B.io.require(writer==plan['writer'],'Indexed writer changed')
    candidate=a.out/'candidate.dem'
    done=subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',str(source),str(schedule),str(candidate)],
                        capture_output=True,text=True,timeout=180)
    (a.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');B.io.require(done.returncode==0,'Opening-history scheduling failed')
    checks=audit(tools,source,candidate,expected,class_id=cid,target_version=base['target_version'],scopes=scopes,
                 last_tick=old_plan['last_tick'],out=a.out)
    tools.check_unchanged();contexts.check_unchanged()
    B.io.require(all(B.io.pin(ref['path'])==ref for ref in [*refs,qr,pr,mapping.reference])and B.pin_demo(source)==qualification['source'],
                 'Opening-history build inputs changed')
    result=dict(schema='opening-history-body-cohort-result.v1',producer=B.io.pin(__file__),plan=pr,qualification=qr,
        source=qualification['source'],candidate=B.pin_demo(candidate),actors=summaries,target_rows=len(expected),scopes=scopes,
        current_resources=mapping.reference,current_contexts=contexts.receipt(),writer=writer,schedule=pin_schedule(schedule),
        scheduled_writes=writes,checks=checks,native_validation_pending=True,conversion_qualified=False,promoted=False,
        scope='Scalar Aim reconstruction after conservative unknown-state warmup. Excluded prefixes and every other pawn/field remain input. Existing clip/time/topology/opaque fields are not regenerated. Native playback,seams,source pose accuracy and rendering remain separate required gates.')
    out=a.out/'result.json'
    with out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(B.io.pin(out));print(result['candidate'])


if __name__=='__main__':main()
