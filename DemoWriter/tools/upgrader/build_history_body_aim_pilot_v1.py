"""One same-generation source pass with a qualified warmup and death gaps.

Only explicitly admitted living scopes are emitted. Unknown opening rows and
dead packets remain input. Existing clips/times/topology are still source data.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess
from . import build_full_living_body_aim_pilot_v1 as B
from .build_single_life_body_cohort_v1 import construct
from .audit_body_aim_candidate_v1 import audit
from .generated_schedule_io_v1 import pin_schedule


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    B.fresh_directory(a.out);pr,plan=B.io.document(a.plan)
    B.io.require(plan['schema']=='history-body-aim-pilot-plan.v1','Explicit qualified history plan required')
    hr,history=B.io.document(plan['history']['path']);cr,cohort=B.io.document(plan['cohort']['path'])
    B.io.require(hr==plan['history']and cr==plan['cohort']and history['source']==cohort['source'],
                 'History and unchanged-source cohort inputs differ')
    actor=history['actor'];pawn=actor['pawn'];wire=actor['pawn_wire'];first=plan['emit_from'];last=plan['last_tick']
    B.io.require(type(first)is int and first>=history['admitted_emission_start_candidate']and
        history['last_divergent_source_tick']<first and len(history['initial_variants'])>=68 and
        history['stable_prefix_updates']>=26 and history['stable_prefix_inputs']=={'(True, False, False)':602},
        'Qualified same-generation source-model convergence required')
    B.io.require(pawn not in{e['actor']['pawn']for e in cohort['actors']},'Warmup pawn was modified by the input cohort')
    source=Path(cohort['candidate']['path']);B.io.require(B.pin_demo(source)==cohort['candidate'],'Current cohort source changed')
    ar,admission=B.io.document(plan['admission']['path']);B.io.require(ar==plan['admission'],'Admission changed')
    entry=next(e for e in admission['actors']if e['actor']==actor)
    B.io.require(entry['source_phase_complete'],'Complete source action phases required')
    scopes=[(pawn,max(first,e['first']),e['last'])for e in entry['living_episodes']if e['last']>=first]
    B.io.require(scopes==[tuple(s)for s in plan['scopes']],'Explicit living scopes differ')
    action_ref,actions=B.io.document(entry['actions']['path']);B.io.require(action_ref==history['actions'],'Source action history changed')
    _,base=B.io.document(plan['reference_plan']['path']);qr,q=B.io.document(base['overlay_qualification']['path'])
    B.io.require(qr==history['prior_qualification'],'Overlay settings changed')
    _,cat=B.io.document(q['catalog']['path']);_,rules=B.io.document(q['deploy_rules']['path']);clips={}
    for ref in cat['batches']:
        actual,value=B.io.document(ref['path']);B.io.require(actual==ref,'Clip metadata changed');clips.update((r['name'],r['metadata'])for r in value['clips'])
    tools=B.Toolset();mapping=B.ResourceIndexMap.current();contexts=B.AimWeaponContexts.current()
    B.io.require(contexts.profile==history['current_contexts']['profile']and mapping.reference==history['current_resources'],
                 'Qualified current classifier/resource inputs differ')
    initial=contexts.get(actions['changes'][0]['weapon'],previous=contexts.cold_context())
    B.io.require(initial=={'category':3,'type':15}and actions['changes'][0]['weapon']=='weapon_ak47',
                 'This opening-history proof requires its explicit first AK input')
    model=B.SourceBodyAimValues(contexts,B.AimEventInputs(clips,rules),pawn_wire=wire,interval=base['interval'],
        settings=q['settings'],initial_context=initial,initial_hand_enabled=False,initial_action_active=False,initial_recovery_active=False)
    a.out.mkdir();raw=a.out/'temporary-history-body.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',str(source),'--entity',str(pawn),'--from','1','--to',str(last),'--output',str(raw)],
                   capture_output=True,check=True,timeout=120)
    state={};index=0;expected=[];warmup=0;living=0;digest=hashlib.sha256()
    for row in csv.DictReader(raw.open(newline='')):
        tick=int(row['tick'])
        if row['life_state']!='0':continue
        living+=1
        while index+1<len(actions['changes'])and actions['changes'][index+1]['tick']<=tick:index+=1
        value=construct(row,actions['changes'][index],model,mapping,base['source_context'],state,base['cache_id'])
        if tick<first:warmup+=1;continue
        B.io.require(any(start<=tick<=end for _,start,end in scopes),'Emitted row outside living scopes')
        expected.append(dict(pawn=pawn,serial=wire>>14,**value))
        digest.update(struct.pack('<iI',tick,len(value['payload']))+value['topology']+value['payload'])
    B.io.require(living==history['counts']['living_rows']and len(expected)==plan['expected_rows'],'Complete qualified history/source coverage required')
    cid=B.class_id(source.read_bytes(),'CCSPlayerPawn');schedule=a.out/'schedule.json';writes=0
    with schedule.open('w',encoding='utf8')as stream:
        stream.write('{"writes":[')
        for row in expected:
            values=[([9,35],'i32',base['target_version']),([9,33],'u32',len(row['payload']))]
            values.extend(([9,33,i],'u32',v)for i,v in enumerate(row['payload']))
            for field,kind,value in values:
                if writes:stream.write(',')
                json.dump(dict(tick=row['tick'],entity_index=pawn,class_id=cid,serial=wire>>14,field_path=field,
                    value=dict(type=kind,value=value)),stream,separators=(',',':'));writes+=1
        stream.write(']}\n')
    wr=B.io.pin(plan['writer']['path']);B.io.require(wr==plan['writer'],'Indexed writer changed')
    candidate=a.out/'candidate.dem'
    done=subprocess.run([wr['path'],'--replace-existing-delta-writes','--allow-create-writes',str(source),str(schedule),str(candidate)],
                        capture_output=True,text=True,timeout=180)
    (a.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');B.io.require(done.returncode==0,'History scheduling failed')
    checks=audit(tools,source,candidate,expected,class_id=cid,target_version=base['target_version'],scopes=scopes,last_tick=last,out=a.out)
    tools.check_unchanged();contexts.check_unchanged()
    B.io.require(B.pin_demo(source)==cohort['candidate']and B.io.pin(a.plan)==pr and B.io.pin(plan['history']['path'])==hr,'History inputs changed')
    result=dict(schema='history-body-aim-pilot-result.v1',producer=B.io.pin(__file__),plan=pr,history=hr,source=cohort['candidate'],
        candidate=B.pin_demo(candidate),actor=actor,scopes=scopes,warmup_rows_unmodified=warmup,source_living_rows=living,
        emitted_rows=len(expected),target_digest=digest.hexdigest().upper(),scheduled_writes=writes,schedule=pin_schedule(schedule),
        current_resources=mapping.reference,current_contexts=contexts.receipt(),writer=wr,raw_export=B.io.pin(raw),checks=checks,
        native_validation_pending=True,conversion_qualified=False,promoted=False)
    report=a.out/'result.json';report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(B.io.pin(report));print(result['candidate'])
    return 0


if __name__=='__main__':raise SystemExit(main())
