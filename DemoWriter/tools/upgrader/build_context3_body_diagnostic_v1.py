"""Retarget a complete declared high1 body interval to installed context3.

This is a diagnostic candidate with full target/complementary wire auditing.
The remaining actors and unresolved high0 prefixes are preserved as inputs.
"""
import argparse
import collections
import hashlib
import struct
import json
import os
from pathlib import Path
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .audit_body_aim_candidate_v1 import audit
from .retarget_task_context_v1 import retarget
from .numeric_report_io_v1 import document
from .checkpoint_field_observations_v1 import reconcile


def mask_mapping(first,second,mapping):
    receipts=[];values=[]
    for path,version in ((first,65538),(second,65539)):
        ref,native=document(path)
        B.io.require(native['state']=='observations_collected' and not native['failures'] and native['process_exit_code']==0 and
            all(native.get(k) for k in ('owned_process_closed','runtime_unchanged','source_unchanged','alias_removed','adapter_sources_unchanged')),
            'Closed successful current mask witness required')
        B.io.require(len(native['samples'])==1 and len(native['samples'][0]['actors'])==1,'One exact mask witness required')
        actor=native['samples'][0]['actors'][0];context=actor['task_serialization_context'];masks=actor['task_mask_bindings']
        expected=mapping.context(2 if version==65538 else version)
        B.io.require(context['two_pass_equal'] and context['recipe_version']==version and
            context['mask_index_bits']==expected['mask_index_bits'] and context['mask_vector_candidate']['count']==expected['mask_count'] and
            masks['two_pass_equal'] and masks['same_tick_time'] and masks['expected_skeleton_name_matches'], 'Bound paired mask context required')
        B.io.require(all(B.io.pin(masks[k]['path'])==masks[k] for k in ('profile','resource_profile')), 'Mask reader profile changed')
        indices=masks['context_to_definition_index']
        B.io.require(None not in indices and len(set(indices))==len(indices)==expected['mask_count'], 'Unique resolved mask definitions required')
        receipts.append(ref);values.append(masks)
    B.io.require(values[0]['skeleton']['resource_id_hex']==values[1]['skeleton']['resource_id_hex'] and
        values[0]['skeleton']['name']==values[1]['skeleton']['name'] and
        values[0]['mask_definition_count']==values[1]['mask_definition_count'], 'Same installed skeleton definitions required')
    target={definition:index for index,definition in enumerate(values[1]['context_to_definition_index'])}
    result={index:target[definition] for index,definition in enumerate(values[0]['context_to_definition_index'])}
    return result,dict(witnesses=receipts,skeleton=values[0]['skeleton']['resource_id_hex'],mapping=result,
                       resource_map=mapping.reference,raw_process_symbol_pointers_compared=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('source','legacy-mask-witness','current-mask-witness','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--pawn',type=int,required=True);p.add_argument('--serial',type=int,required=True)
    p.add_argument('--first',type=int,required=True);p.add_argument('--last',type=int,required=True)
    a=p.parse_args(argv);B.fresh_directory(a.out);source=B.pin_demo(a.source);data=a.source.read_bytes()
    B.io.require(2<=a.first<a.last<=6570 and 0<a.pawn<16384 and 0<=a.serial<1024,'Bounded explicit actor interval required')
    mapping=B.ResourceIndexMap.current();mask_map,mask_proof=mask_mapping(a.legacy_mask_witness,a.current_mask_witness,mapping)
    context=dict(mapping.context(2),recipe_version=65538);cid=B.class_id(data,'CCSPlayerPawn');tools=B.Toolset()
    labels=sorted({f[2]for f in B.wire.frames(data)if f[1]&~64 in(7,13)and a.first<=f[2]<=a.last})
    checkpoints={f[2]for f in B.wire.frames(data)if f[1]&~64==13};B.io.require(labels[0]==a.first and labels[-1]==a.last,'Recorded endpoints required')
    a.out.mkdir();temporary=[];repeats=[]
    def fields(queries,name):
        path=a.out/(name+'.query.json');temporary.append(path)
        path.write_text(json.dumps(dict(queries=queries)),encoding='utf8',newline='')
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(a.source),str(path)],timeout=180)
        B.io.require(len(raw)<24*1024**2,'Bounded full-vector response required')
        rows,evidence=reconcile(json.loads(raw),checkpoints);repeats.extend(evidence);return rows
    def query(t,paths):return dict(tick=t,entity_id=a.pawn,serial=a.serial,class_id=cid,field_paths=paths)
    headers=collections.defaultdict(dict)
    for start in range(0,len(labels),512):
        for r in fields([query(t,[[9,35],[9,34],[9,33]])for t in labels[start:start+512]],'header-'+str(start)):
            B.io.require(r['entity_id']==a.pawn and r['serial']==a.serial,'Exact source actor required')
            headers[r['tick']][tuple(r['field_path'])]=r['value']
    expected=[];sample_pairs=collections.Counter();mask_pairs=collections.Counter();tail_counts=collections.Counter();digest=hashlib.sha256()
    for start in range(0,len(labels),128):
        chunk=labels[start:start+128];queries=[];values=collections.defaultdict(dict)
        for tick in chunk:
            h=headers[tick];B.io.require(h[9,35]=='I32(65538)','Every source row must already have all high1 fields')
            slot=int(h[9,34][4:-1]);count=int(h[9,33][4:-1]);B.io.require(0<count<=512 and 0<=slot<256,'Bounded resident source vector required')
            queries.append(query(tick,[[9,32,slot,0]]+[[9,33,i]for i in range(count)]))
        for r in fields(queries,'vectors-'+str(start)):
            B.io.require(r['entity_id']==a.pawn and r['serial']==a.serial,'Exact payload actor required')
            values[r['tick']][tuple(r['field_path'])]=r['value']
        for tick in chunk:
            h=headers[tick];v=values[tick];slot=int(h[9,34][4:-1]);count=int(h[9,33][4:-1])
            top=bytes(json.loads(v[9,32,slot,0][7:-1]));payload=bytes(int(v[9,33,i][4:-1])for i in range(count))
            result=retarget(top,payload,context,mapping,mask_map)
            expected.append(dict(pawn=a.pawn,serial=a.serial,tick=tick,slot=slot,topology=top,payload=result['payload']))
            sample_pairs.update((r['name'],r['source_index'],r['target_index'])for r in result['samples'])
            mask_pairs.update((r['source_index'],r['target_index'])for r in result['masks'])
            digest.update(struct.pack('<iI',tick,len(result['payload']))+top+result['payload'])
            tail_counts[result['retained_zero_suffix_bits']]+=1
    schedule=a.out/'schedule.json';writes=0
    with schedule.open('x',encoding='utf8',newline='')as stream:
        stream.write('{"writes":[')
        for r in expected:
            entries=[([9,35],'i32',65539),([9,33],'u32',len(r['payload']))]+[([9,33,i],'u32',v)for i,v in enumerate(r['payload'])]
            for path,kind,value in entries:
                if writes:stream.write(',')
                json.dump(dict(tick=r['tick'],entity_index=a.pawn,class_id=cid,serial=a.serial,field_path=path,
                    value=dict(type=kind,value=value)),stream,separators=(',',':'));writes+=1
        stream.write(']}\n')
    writer=B.io.SCRATCH/'schedule-index-source-build-20261117-v1/target/release/schedule-entity-fields-indexed.exe'
    B.io.require(B.io.pin(writer)['sha256']=='F6240F78A18E74FB95AE603A6503E9204EFE7DAFA9E0EDD1F59B7C466D4A8D2F','Reviewed indexed writer required')
    target=a.out/'candidate.dem';proc=subprocess.run([str(writer),'--replace-existing-delta-writes','--allow-create-writes',
        str(a.source),str(schedule),str(target)],capture_output=True,text=True,timeout=180)
    (a.out/'scheduler.log').write_text(proc.stdout+proc.stderr,encoding='utf8');proc.check_returncode()
    checks=audit(tools,a.source,target,expected,class_id=cid,target_version=65539,scopes=[(a.pawn,a.first,a.last)],last_tick=6570,out=a.out)
    temporary.append(a.out/'temporary-target-query.json');tools.check_unchanged()
    B.io.require(B.pin_demo(a.source)==source and B.io.pin(mapping.reference['path'])==mapping.reference,'Source or resource map changed')
    report=dict(schema='context3-body-retarget-diagnostic.v1',producer=B.io.pin(__file__),retargeter=B.io.pin(Path(retarget.__code__.co_filename)),
        source=source,candidate=B.pin_demo(target),pawn=a.pawn,serial=a.serial,first=a.first,last=a.last,rows=len(expected),
        mask_proof=mask_proof,resource_map=mapping.reference,zero_suffix_counts=dict(tail_counts),target_digest=digest.hexdigest().upper(),
        sample_translations=[dict(name=k[0],source=k[1],target=k[2],occurrences=v)for k,v in sorted(sample_pairs.items())],
        mask_translations=[dict(source=k[0],target=k[1],occurrences=v)for k,v in sorted(mask_pairs.items())],
        schedule=B.io.pin(schedule),writer=B.io.pin(writer),checks=checks,temporary_retired=[B.io.pin(p)for p in temporary],
        diagnostic_only=True,native_pending=True,conversion_qualified=False,promoted=False)
    with (a.out/'result.json').open('x',encoding='utf8',newline='')as stream:json.dump(report,stream,indent=2);stream.write('\n')
    for path in temporary:
        B.io.ordinary_path(path,(B.io.SCRATCH,))
        subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:CONTEXT3_TEMP -ErrorAction Stop'],
                       env={**os.environ,'CONTEXT3_TEMP':str(path)},check=True,capture_output=True)
    print(json.dumps(dict(candidate=report['candidate'],rows=len(expected),zero_suffix_counts=dict(tail_counts))))
    return 0


if __name__=='__main__':raise SystemExit(main())
