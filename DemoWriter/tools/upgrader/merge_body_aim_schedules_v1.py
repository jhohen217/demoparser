"""Combine disjoint body histories into one ordered, conflict-checked DEM pass."""
import argparse
import heapq
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .generated_schedule_io_v1 import pin_schedule,MAX_SCHEDULE


def ordered(rows):
    previous=None
    for row in rows:
        key=row['tick'],row['entity_index']
        if previous is not None and key<previous:raise ValueError('Input schedule is not in tick/entity order')
        previous=key;yield row


def merged_writes(schedules):
    point=None;paths=set();generation=None
    for row in heapq.merge(*(ordered(s)for s in schedules),key=lambda r:(r['tick'],r['entity_index'])):
        key=row['tick'],row['entity_index'];identity=row['class_id'],row['serial'];path=tuple(row['field_path'])
        if point!=key:point=key;paths=set();generation=identity
        if identity!=generation:raise ValueError('Conflicting scheduled entity generation')
        if path in paths:raise ValueError('Conflicting body field writes; no implicit last-writer-wins')
        if path!=(9,35)and path[:2]!=(9,33):raise ValueError('Only body version and dynamic payload may be merged')
        paths.add(path);yield row


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--source-sha256',required=True)
    p.add_argument('--schedules',type=Path,nargs='+',required=True);p.add_argument('--writer',type=Path,required=True)
    p.add_argument('--writer-sha256',required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--parity-candidate',type=Path,help='Require byte equality with the separately audited serial composition')
    a=p.parse_args(argv);fresh_directory(a.out)
    io.require(1<=len(a.schedules)<=10,'One to ten explicit body schedules required')
    source=pin_demo(a.source);writer=io.pin(a.writer)
    io.require(source['sha256']==a.source_sha256.upper()and writer['sha256']==a.writer_sha256.upper(),'Exact source/indexed writer required')
    refs=[pin_schedule(path)for path in a.schedules]
    io.require(sum(r['bytes']for r in refs)<=MAX_SCHEDULE,'Bounded complete combined schedule required')
    schedules=[]
    for ref in refs:
        with Path(ref['path']).open('rb')as f:
            obj=json.load(f,object_pairs_hook=io.unique_pairs)
        io.require(set(obj)=={'writes'}and isinstance(obj['writes'],list),'Explicit scalar schedule required');schedules.append(obj['writes'])
    a.out.mkdir();schedule=a.out/'schedule.json';count=0
    with schedule.open('w',encoding='utf8')as f:
        f.write('{"writes":[')
        for row in merged_writes(schedules):
            if count:f.write(',')
            json.dump(row,f,separators=(',',':'));count+=1
        f.write(']}\n')
    target=a.out/'candidate.dem'
    done=subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',source['path'],str(schedule),str(target)],
                        capture_output=True,text=True,timeout=180)
    (a.out/'scheduler.log').write_text(done.stdout+done.stderr,encoding='utf8');io.require(done.returncode==0,'Combined body scheduling failed')
    result=pin_demo(target);parity=None
    if a.parity_candidate:
        parity=pin_demo(a.parity_candidate)
        io.require((result['bytes'],result['sha256'])==(parity['bytes'],parity['sha256']),'Combined one-pass output differs from audited serial composition')
    io.require(pin_demo(a.source)==source and io.pin(a.writer)==writer and all(pin_schedule(ref['path'])==ref for ref in refs),
               'Merge inputs changed')
    report=dict(schema='one-pass-body-schedule-composition.v1',producer=io.pin(__file__),source=source,writer=writer,
        input_schedules=refs,schedule=pin_schedule(schedule),scheduled_writes=count,candidate=result,byte_parity_reference=parity,
        all_conflicts_refused=True,native_validation_transfers_only_if_exact_byte_identity=parity is not None,
        conversion_qualified=False,promoted=False)
    f=a.out/'result.json';f.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8');print(io.pin(f));print(result)
    return 0


if __name__=='__main__':raise SystemExit(main())
