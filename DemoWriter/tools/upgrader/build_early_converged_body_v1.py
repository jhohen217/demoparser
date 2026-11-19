"""Emit an earlier source-proven scalar interval into a separate candidate.

The current native resource ordering, classifier, compiled assets and scalar
primitives must be qualified independently. Existing task topology, samplers,
angles and opaque bits remain inputs. Earlier cache initialization and native
seams are explicit subsequent gates, not implied by this build.
"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .aim_payload_builder_2000943_v1 import build
from .aim_weapon_context_2000947_v1 import AimWeaponContexts
from .task_resource_index_map_v2 import ResourceIndexMap
from .audit_body_aim_candidate_v1 import audit


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv);B.fresh_directory(args.out)
    root=B.io.SCRATCH
    parent_ref,parent=B.io.document(root/'opening-known-prefix-cohort-2000946-v4/result.json')
    proof_ref,proof=B.io.document(root/'c1-forced-grip-history-2000947-v1/result.json')
    qualification_ref,qualification=B.io.document(proof['qualification']['path'])
    B.io.require(qualification_ref==proof['qualification']==parent['qualification']
        and proof['old_full_witness_reproduced_exactly'] and proof['temporary_export_retired'],
        'Exact complete source convergence proof required')
    for ref in proof['dependencies']+[proof['producer'],proof['proof_producer']]:
        B.io.require(B.io.pin(ref['path'])==ref,'Source convergence dependency changed')
    current=ResourceIndexMap.current();contexts=AimWeaponContexts.current();tools=B.Toolset()
    old_ref,old=B.io.document(qualification['current_resources']['path'])
    B.io.require(old_ref==qualification['current_resources'] and current.document['contexts']==old['contexts']
        and current.document['resources']==old['resources'],'Every current resource identity and index must agree')
    old_context_ref,old_context=B.io.document(qualification['current_contexts']['profile']['path'])
    B.io.require(old_context_ref==qualification['current_contexts']['profile'] and contexts._weapons==
        {name:(r['category'],r['type']) for name,r in old_context['weapons'].items()},
        'The complete current classifier must preserve the qualified source interpretation')
    assets_ref,assets=B.io.document(root/'body-animation-assets-2000947-v1.json')
    primitive_ref,primitives=B.io.document(root/'aim-scalar-primitives-2000947-v1.json')
    cache_ref,cache=B.io.document(root/'earlier-grip-cache-qualification-2000947-v1.audit.json')
    B.io.require(assets['exact_payloads']==1048 and assets['client']==contexts.client
        and assets['current_vpk']==contexts.vpk and primitives['client']==contexts.client
        and cache['client']==contexts.client and cache['source_hand_flag_skips_cached_blend_block'],
        'Qualified current assets,primitives and earlier-entry cache branch required')
    source=Path(parent['candidate']['path'])
    B.io.require(B.pin_demo(source)==parent['candidate'],'Exact unmodified parent candidate required')
    actor=proof['pawn'];first=proof['new_model_full_admission'];last=proof['old_full_admission']-1
    B.io.require(first==428 and last==449 and actor['pawn']==152,'Reviewed earlier source interval required')
    intended={r['tick']:r for r in proof['newly_known_scalar_rows'] if first<=r['tick']<=last}
    B.io.require(set(intended)==set(range(first,last+1)),'Every newly admitted source publication required')
    B.io.require(intended[first]['source_inputs']['fields']['member94.raw1']==1,
                 'Known source flag must skip cached blend at the new entry')
    context=dict(recipe_version=2,**current.context(2))
    args.out.mkdir();raw=args.out/'temporary-source.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',str(source),'--entity',str(actor['pawn']),
        '--from',str(first),'--to',str(last),'--output',str(raw)],check=True,capture_output=True,timeout=120)
    expected=[];edits=[]
    with raw.open(newline='')as stream:
        for row in csv.DictReader(stream):
            tick=int(row['tick']);entry=intended[tick]
            topology=bytes.fromhex(row['topology_hex'])
            payload=bytes(int(row['b'+str(i)])for i in range(int(row['payload_len'])))
            decoded=B.decode(topology,payload,context)
            fields={r['name']:r['raw'] for r in decoded['payload']['fields']}
            aim,=[t for t in decoded['tasks'] if t['type_id']==14];prefix=f"task{aim['index']}.aim."
            values=dict(entry['source_inputs']['fields']);values['member70.raw6']=0
            B.io.require(fields['header']==entry['body_header'] and all(fields[prefix+name]==values[name]
                for name in ('member80.raw8','member84.raw8','member97.raw3','member98.raw5')),
                'Published source clock and already known parent fields must agree exactly')
            target=build(topology,payload,context,values)
            expected.append(dict(pawn=actor['pawn'],serial=actor['pawn_wire']>>14,tick=tick,
                                 slot=int(row['slot']),topology=topology,payload=target['payload']))
            edits.append(dict(tick=tick,body_header=fields['header'],fields=values,
                opaque_suffix_preserved=target['opaque_suffix_preserved'],
                non_target_fields_preserved=target['non_target_fields_preserved']))
    B.io.require([r['tick']for r in expected]==list(range(first,last+1)),'Full ordered earlier interval required')
    cid=B.class_id(source.read_bytes(),'CCSPlayerPawn');writes=[]
    for row in expected:
        fields=[([9,35],'i32',65538),([9,33],'u32',len(row['payload']))]
        fields += [([9,33,i],'u32',v)for i,v in enumerate(row['payload'])]
        writes += [dict(tick=row['tick'],entity_index=row['pawn'],class_id=cid,serial=row['serial'],
                        field_path=path,value=dict(type=kind,value=value))for path,kind,value in fields]
    schedule=args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes)),encoding='utf8',newline='')
    writer=B.io.pin(parent['writer']['path']);B.io.require(writer==parent['writer'],'Reviewed indexed writer changed')
    candidate=args.out/'candidate.dem'
    done=subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',
        str(source),str(schedule),str(candidate)],capture_output=True,text=True,timeout=180)
    (args.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');done.check_returncode()
    source_plan_ref,source_plan=B.io.document(qualification['plan']['path'])
    B.io.require(source_plan_ref==qualification['plan'],'Complete source scope changed')
    checks=audit(tools,source,candidate,expected,class_id=cid,target_version=65538,
                 scopes=[(actor['pawn'],first,last)],last_tick=source_plan['last_tick'],out=args.out)
    tools.check_unchanged();contexts.check_unchanged()
    refs=[parent_ref,proof_ref,qualification_ref,current.reference,contexts.profile,
          assets_ref,primitive_ref,cache_ref,old_ref,old_context_ref,writer,source_plan_ref]
    B.io.require(all(B.io.pin(r['path'])==r for r in refs) and B.pin_demo(source)==parent['candidate'],
                 'Build input changed')
    result=dict(schema='source-proven-earlier-body-interval.v1',producer=B.io.pin(__file__),
        source=parent['candidate'],candidate=B.pin_demo(candidate),parent=parent_ref,source_proof=proof_ref,
        current_environment=dict(resource_map=current.reference,contexts=contexts.profile,
                                 assets=assets_ref,primitives=primitive_ref,cache_branch=cache_ref),
        dependencies=refs,pawn=actor,interval=[first,last],rows=len(expected),edits=edits,checks=checks,
        schedule=B.io.pin(schedule),writer=writer,tools=tools.receipt(),
        native_cache_initialization_qualified=False,native_seams_qualified=False,
        required_new_entry_pairs=[[427,428],[428,429]],existing_full19_focus_preserved=True,
        original_parent_failure_replaced=False,conversion_qualified=False,promoted=False)
    temporaries=[raw,args.out/'temporary-target-query.json']
    result['temporary_exports']=[B.io.pin(p)for p in temporaries]
    # Save the completed numeric audit before removing its reproducible exports.
    report=args.out/'result.json'
    with report.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    for path in temporaries:
        B.io.ordinary_path(path,(B.io.SCRATCH,))
        subprocess.run(['powershell.exe','-NoProfile','-Command',
            '$p=$env:EARLY_BODY_EXPORT; $f=[System.IO.File]::Open($p,[System.IO.FileMode]::Open,'
            '[System.IO.FileAccess]::Read,[System.IO.FileShare]::None); $f.Dispose(); '
            'Remove-Item -LiteralPath $p -ErrorAction Stop'],
            env={**os.environ,'EARLY_BODY_EXPORT':str(path)},check=True,capture_output=True)
    result['temporary_exports_retired']=True
    report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8',newline='')
    print(json.dumps(dict(report=B.io.pin(report),candidate=result['candidate'],rows=len(expected))))


if __name__=='__main__':main()
