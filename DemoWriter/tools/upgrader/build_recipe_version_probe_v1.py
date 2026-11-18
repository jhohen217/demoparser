"""Change only the low recipe-version word at one recorded high1 pawn tick.

This diagnostic keeps every payload byte and context resource index unchanged.
It tests whether the entity version value selects a different native table.
"""
import argparse
import json
from pathlib import Path
import subprocess

from . import build_full_living_body_aim_pilot_v1 as B
from .audit_body_aim_candidate_v1 import audit


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--pawn',type=int,required=True);p.add_argument('--serial',type=int,required=True)
    p.add_argument('--tick',type=int,required=True);a=p.parse_args(argv)
    B.fresh_directory(a.out);source=B.pin_demo(a.source);data=a.source.read_bytes();tools=B.Toolset()
    cid=B.class_id(data,'CCSPlayerPawn');a.out.mkdir()
    query=a.out/'source.query.json'
    def read(paths):
        query.write_text(json.dumps(dict(queries=[dict(tick=a.tick,entity_id=a.pawn,serial=a.serial,
            class_id=cid,field_paths=paths)])),encoding='utf8')
        rows=json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),str(a.source),str(query)],timeout=120))
        B.io.require(len(rows)==len(paths) and all(r['entity_id']==a.pawn and r['serial']==a.serial and r['tick']==a.tick for r in rows),
                     'One exact recorded pawn generation required')
        return {tuple(r['field_path']):r['value']for r in rows}
    header=read([[9,35],[9,34],[9,33]])
    B.io.require(header[9,35]=='I32(65538)','Only the observed low2/high1 source is admitted')
    slot=int(header[9,34][4:-1]);count=int(header[9,33][4:-1])
    B.io.require(0<=slot<256 and 4<=count<=512,'Bounded exact source vector required')
    fields=read([[9,32,slot,0]]+[[9,33,i]for i in range(count)])
    topology=bytes(json.loads(fields[9,32,slot,0][7:-1]))
    payload=bytes(int(fields[9,33,i][4:-1])for i in range(count))
    schedule=a.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=[dict(tick=a.tick,entity_index=a.pawn,class_id=cid,serial=a.serial,
        field_path=[9,35],value=dict(type='i32',value=65539))])),encoding='utf8')
    writer=B.io.SCRATCH/'schedule-index-source-build-20261117-v1/target/release/schedule-entity-fields-indexed.exe'
    B.io.require(B.io.pin(writer)['sha256']=='F6240F78A18E74FB95AE603A6503E9204EFE7DAFA9E0EDD1F59B7C466D4A8D2F','Reviewed writer required')
    target=a.out/'candidate.dem'
    done=subprocess.run([str(writer),'--replace-existing-delta-writes','--allow-create-writes',str(a.source),str(schedule),str(target)],
                        capture_output=True,text=True,timeout=120)
    (a.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');done.check_returncode()
    expected=[dict(pawn=a.pawn,serial=a.serial,tick=a.tick,slot=slot,topology=topology,payload=payload)]
    checks=audit(tools,a.source,target,expected,class_id=cid,target_version=65539,
                 scopes=[(a.pawn,a.tick,a.tick)],last_tick=6570,out=a.out)
    tools.check_unchanged();B.io.require(B.pin_demo(a.source)==source,'Source changed')
    result=dict(schema='recipe-version-only-probe.v1',producer=B.io.pin(__file__),source=source,candidate=B.pin_demo(target),
        pawn=a.pawn,serial=a.serial,tick=a.tick,old_version=65538,new_version=65539,payload_unchanged=True,
        schedule=B.io.pin(schedule),writer=B.io.pin(writer),checks=checks,native_pending=True,diagnostic_only=True,
        conversion_qualified=False,promoted=False)
    with (a.out/'result.json').open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(candidate=result['candidate'])))
    return 0


if __name__=='__main__':raise SystemExit(main())
