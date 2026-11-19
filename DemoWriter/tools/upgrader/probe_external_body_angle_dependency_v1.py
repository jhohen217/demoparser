"""Causal CPU-only test of the public converter's body-angle dependency.

This intentionally rotates one old pawn by ninety degrees for a bounded
window. It is never a production repair. Every target resident field is
compared, and the original angle is restored at the first following packet.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import EXE_SHA, R22_SHA, normalize_r22, normalize_opening, event_rows, wire
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import motion_value
from .checkpoint_field_observations_v1 import reconcile

LABELS=list(range(428,460))
CHECK_LABELS=[427,*LABELS,460,461]

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest().upper()

def key(row):return row['tick'],tuple(row['field_path'])

def recipe_field(row):
    return any(name in row['field_name'] for name in (
        'm_SerializePoseRecipeAG2Dynamic','m_nSerializePoseRecipeAG2ActiveSlot',
        'm_nSerializePoseRecipeVersionAG2','m_topology')) or row['field_path']==[9,33]

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--writer',type=Path,required=True)
    p.add_argument('--writer-sha256',required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    source=pin_demo(a.source);io.require(source['sha256']==R22_SHA,'Exact original r22 source required')
    writer=io.pin(a.writer);io.require(writer['sha256']==a.writer_sha256.upper(),'Exact explicit angle writer required')
    exe=io.ROOT/'cs2-demo-upgrade-0.2.1.exe';converter=io.pin(exe)
    io.require(converter['sha256']==EXE_SHA,'Pinned external converter required')
    tools=Toolset();a.out.mkdir();query_no=0;query_definitions=[];duplicates=[]
    def fields(demo,labels):
        nonlocal query_no
        data=demo.read_bytes();cid=class_id(data,'CCSPlayerPawn')
        checkpoints={f[2]for f in wire.frames(data)if f[1]&~64==13}
        result=[]
        for start in range(0,len(labels),4):
            query_no+=1
            queries=[dict(tick=t,entity_id=152,class_id=cid,serial=101,field_paths=[])for t in labels[start:start+4]]
            q=a.out/f'query-{query_no:03}.json'
            with q.open('x',encoding='utf8')as f:json.dump(dict(queries=queries),f)
            query_definitions.append(dict(path=str(q),queries=queries,demo=pin_demo(demo)))
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(q)],timeout=180)
            io.require(len(raw)<16*1024**2,'Bounded four-label resident response required')
            rows,repeats=reconcile(json.loads(raw),checkpoints);duplicates.extend(repeats);result.extend(rows)
        io.require({r['tick']for r in result}==set(labels),'All requested labels required')
        io.require(all(r['entity_id']==152 and r['serial']==101 and r['class_id']==cid for r in result),'Exact pawn lifetime required')
        io.require(len({key(r)for r in result})==len(result),'Unique resident fields required')
        return result
    originals=fields(a.source,CHECK_LABELS)
    rotations={r['tick']:r for r in originals if r['field_name'].endswith('.CBodyComponentBaseAnimGraph.m_angRotation')}
    io.require(set(rotations)==set(CHECK_LABELS),'Unique source scene rotation required')
    schedule=[]
    for tick in [*LABELS,460]:
        row=rotations[tick];angles=motion_value('m_angRotation',row['value'])
        if tick in LABELS:angles[1]=(angles[1]+90+180)%360-180
        schedule.append(dict(tick=tick,entity_index=152,class_id=row['class_id'],serial=101,
            field_path=row['field_path'],angles=angles,max_abs_error=0.0002))
    schedule_path=a.out/'angle-schedule.json'
    with schedule_path.open('x',encoding='utf8')as f:json.dump(dict(writes=schedule),f,indent=2)
    variant=a.out/'body-angle-only.dem'
    run=subprocess.run([str(a.writer),str(a.source),str(schedule_path),str(variant)],capture_output=True,timeout=180)
    (a.out/'writer.log').write_bytes(run.stdout+run.stderr)
    io.require(run.returncode==0,'Angle writer failed; retained writer.log')
    changed=fields(variant,CHECK_LABELS);before={key(r):r for r in originals};after={key(r):r for r in changed}
    io.require(set(before)==set(after),'Input resident path set changed')
    input_changes=[]
    for identity in sorted(before):
        if before[identity]!=after[identity]:
            left,right=before[identity],after[identity]
            io.require(left['tick']in LABELS and left['field_path']==rotations[left['tick']]['field_path']
                and {k:v for k,v in left.items()if k!='value'}=={k:v for k,v in right.items()if k!='value'},
                'Unexpected non-angle input change')
            expected=next(s['angles']for s in schedule if s['tick']==left['tick'])
            actual=motion_value('m_angRotation',right['value'])
            io.require(max(abs(x-y)for x,y in zip(expected,actual))<=0.00021,'Angle readback mismatch')
            input_changes.append(dict(tick=left['tick'],before=left['value'],after=right['value']))
    io.require(len(input_changes)==32,'Every causal angle must change; outside labels must be restored')
    old_frames=list(wire.frames(a.source.read_bytes()));new_frames=list(wire.frames(variant.read_bytes()))
    io.require(len(old_frames)==len(new_frames)and all((x[1]&~64,x[2])==(y[1]&~64,y[2])for x,y in zip(old_frames,new_frames)),
        'Frame identities or clock labels changed')
    changed_frames=[x[2]for x,y in zip(old_frames,new_frames)if x[4]!=y[4]]
    io.require(set(changed_frames)<=set(LABELS+[460]),'Changes outside scheduled packet frames')
    original_events=event_rows(a.source);io.require(event_rows(variant)==original_events,'Original source events changed')
    outputs={};adaptations={}
    for role,demo in [('baseline',a.source),('rotated_body',variant)]:
        prepared,adapt=(normalize_r22 if role=='baseline'else normalize_opening)(demo.read_bytes())
        prepared_path=a.out/(role+'-prepared.dem');prepared_path.write_bytes(prepared)
        output=a.out/(role+'-converted.dem')
        run=subprocess.run([str(exe),'upgrade',str(prepared_path),'-o',str(output),'--threads','4','--full-check','-v'],
            cwd=a.out,capture_output=True,timeout=1200)
        (a.out/(role+'-conversion.log')).write_bytes(run.stdout+run.stderr)
        io.require(run.returncode==0,'External conversion failed: '+role)
        io.require(event_rows(output)==original_events,'Conversion events changed: '+role)
        outputs[role]=output;adaptations[role]=dict(input=pin_demo(prepared_path),normalization=adapt,output=pin_demo(output))
        print(role+' converted',flush=True)
    output_fields={role:fields(demo,CHECK_LABELS)for role,demo in outputs.items()}
    lookups={role:{key(r):r for r in rows}for role,rows in output_fields.items()}
    differences=[];recipe_snapshots=[];counts=collections.Counter()
    for identity in sorted(set(lookups['baseline'])|set(lookups['rotated_body'])):
        left=lookups['baseline'].get(identity);right=lookups['rotated_body'].get(identity)
        if left!=right:
            representative=left or right;name=representative['field_name']
            category='recipe'if recipe_field(representative)else'body_rotation'if name.endswith('.m_angRotation')else'other'
            counts[category]+=1;differences.append(dict(tick=representative['tick'],path=representative['field_path'],field=name,
                category=category,before=left['value']if left else None,after=right['value']if right else None))
    for t in CHECK_LABELS:
        selected={role:[dict(path=r['field_path'],field=r['field_name'],value=r['value'])
            for r in rows if r['tick']==t and recipe_field(r)]for role,rows in output_fields.items()}
        io.require(all(selected.values()),'Recipe fields must be present in each converted label')
        recipe_snapshots.append(dict(tick=t,**selected,identical=selected['baseline']==selected['rotated_body']))
    tools.check_unchanged()
    io.require(pin_demo(a.source)==source and io.pin(a.writer)==writer and io.pin(exe)==converter,'Pinned input/tool changed')
    result=dict(schema='external-body-angle-dependency.v1',producer=io.pin(__file__),source=source,writer=writer,
        converter=converter,toolset=tools.receipt(),labels=LABELS,check_labels=CHECK_LABELS,angle_delta_degrees=90,
        original_source_unchanged=True,current_candidate_unchanged=True,variant=pin_demo(variant),
        schedule=io.pin(schedule_path),original_resident_fields_compared=len(originals),input_changes=input_changes,
        other_resident_input_fields_unchanged=True,changed_frame_labels=changed_frames,event_count=len(original_events),
        events_unchanged=True,conversions=adaptations,output_field_change_counts=dict(counts),output_differences=differences,
        complete_resident_recipe_fields=recipe_snapshots,query_definitions=query_definitions,identical_checkpoint_fields=duplicates,
        recipe_changed_labels=[r['tick']for r in recipe_snapshots if not r['identical']],
        native_run=False,production_repair=False,conversion_qualified=False,promoted=False,
        limits='One exact pawn/window and a deliberately counterfactual body rotation. Recipe dependence is not pose correctness or current-build compatibility.')
    report=a.out/'comparison.json'
    with report.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(report),output_changes=dict(counts),recipe_changed_labels=result['recipe_changed_labels'])))

if __name__=='__main__':main()
