"""CPU-only causal locomotion test: hold or double original horizontal motion.

Only one pawn's two no-scale origin offsets change. Graph variables, source
angles, clocks, events and all other resident fields remain untouched. The
counterfactuals are diagnostic inputs, never production candidates.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .current_toolset_v1 import Toolset
from .external_cs2_upgrader_v1 import EXE_SHA,R22_SHA,normalize_r22,normalize_opening,event_rows,wire
from .source_state_deltas_v1 import expand,canonical
from .source_scene_origin_v1 import origin
from .source_aim_values_v1 import f32
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile
from .probe_external_body_angle_dependency_v1 import recipe_field,key
from .audit_external_body_angle_task_changes_v1 import typed
from .animtask_context_codec_2000943_v1 import decode,encode_fields
from .task_resource_index_map_v2 import ResourceIndexMap

LABELS=list(range(428,460));CHECK=[427,*LABELS,460,461]

def snapshot(rows,mapping):
    fields={tuple(r['field_path']):r['value']for r in rows};slot=typed(fields[9,34],'U32');version=typed(fields[9,35],'I32')
    size=typed(fields[9,33],'U32');top=bytes(typed(fields[9,32,slot,0],'Binary'));blob=bytes(typed(fields[9,33,i],'U32')for i in range(size))
    io.require(version==2,'Only the explicit low2 output context is supported')
    context=dict(mapping.context(2),recipe_version=version);parsed=decode(top,blob,context)
    io.require(encode_fields(parsed['topology'])==top and encode_fields(parsed['payload'])==blob,'Full task-vector reconstruction required')
    samples=[]
    for task in parsed['tasks']:
        if task['type_id']!=1:continue
        prefix=f"task{task['index']}.sample.";values={f['name'][len(prefix):]:f['raw']for f in parsed['payload']['fields']if f['name'].startswith(prefix)}
        index=values['resource_index'];samples.append(dict(task=task['index'],resource_index=index,resource=mapping.resource_name(index,2),time_raw16=values['normalized_time_raw16']))
    return dict(slot=slot,version=version,topology_hex=top.hex().upper(),payload_hex=blob.hex().upper(),samples=samples,
        blend_fields=[f for f in parsed['payload']['fields']if'.blend.'in f['name']],decoded=parsed)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('catalog','writer','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--writer-sha256',required=True);a=p.parse_args(argv);fresh_directory(a.out)
    cr,catalog=document(a.catalog);source=catalog['source'];io.require(source['sha256']==R22_SHA and pin_demo(source['path'])==source,'Exact unchanged r22 catalog source required')
    writer=io.pin(a.writer);io.require(writer['sha256']==a.writer_sha256.upper(),'Explicit indexed writer required')
    exe=io.ROOT/'cs2-demo-upgrade-0.2.1.exe';converter=io.pin(exe);io.require(converter['sha256']==EXE_SHA,'Exact public converter required')
    reader=catalog['packet_reader'];io.require(io.pin(reader['path'])==reader,'Exact provenance-aware reader required')
    actor,=[r for r in catalog['actors']if r['actor']['pawn']==152];ar,ad=document(Path(actor['catalog']['path']));io.require(ar==actor['catalog']and actor['actor']['pawn_wire']==1654936,'Exact original pawn lifetime required')
    clocks=[(r['label'],r['server_tick'])for r in catalog['clock']];states={t:v for t,_,v in expand(ad['records'],clocks)if t in CHECK}
    io.require(set(states)==set(CHECK),'Every diagnostic source state required');anchor=origin(states[427]);a.out.mkdir();definitions=[];counter=0
    def fields(demo):
        nonlocal counter
        data=demo.read_bytes();cid=class_id(data,'CCSPlayerPawn');result=[];checkpoints={f[2]for f in wire.frames(data)if f[1]&~64==13}
        for start in range(0,len(CHECK),4):
            counter+=1;queries=[dict(tick=t,entity_id=152,class_id=cid,serial=101,field_paths=[])for t in CHECK[start:start+4]]
            path=a.out/f'query-{counter:03}.json'
            with path.open('x',encoding='utf8')as f:json.dump(dict(queries=queries),f)
            definitions.append(dict(path=str(path),queries=queries,demo=pin_demo(demo)))
            raw=subprocess.check_output([reader['path'],str(demo),str(path)],timeout=180);io.require(len(raw)<16*1024**2,'Bounded four-label source reply required')
            rows=[]
            for row in json.loads(raw):rows.append({k:v for k,v in row.items()if k not in('source_frame_ordinal','source_frame_command')})
            rows,_=reconcile(rows,checkpoints);result.extend(rows)
        io.require({r['tick']for r in result}==set(CHECK)and len({key(r)for r in result})==len(result),'Complete unique target lifetime states required')
        return result
    original=fields(Path(source['path']));before={key(r):r for r in original};variants={};input_audits={};event_list=event_rows(Path(source['path']))
    for role,scale in [('held_xy',0.),('double_xy',2.)]:
        schedule=[]
        for t in [*LABELS,460]:
            pos=origin(states[t])
            for axis,i in [('X',0),('Y',1)]:
                value=states[t]['m_vec'+axis]if t==460 else f32(f32(anchor[i]+f32(scale*f32(pos[i]-anchor[i])))-f32(states[t]['m_cell'+axis]*512-16384))
                schedule.append(dict(tick=t,entity_index=152,class_id=41,serial=101,field_path=catalog['fields']['m_vec'+axis]['path'],value=dict(type='f32',value=value)))
        sp=a.out/(role+'-schedule.json');sp.write_text(json.dumps(dict(writes=schedule),indent=2),encoding='utf8');variant=a.out/(role+'-source.dem')
        run=subprocess.run([str(a.writer),'--replace-existing-delta-writes',source['path'],str(sp),str(variant)],capture_output=True,timeout=180)
        (a.out/(role+'-writer.log')).write_bytes(run.stdout+run.stderr);io.require(run.returncode==0,'Motion writer failed: '+role)
        after={key(r):r for r in fields(variant)};io.require(set(before)==set(after),'Resident source field set differs')
        allowed={tuple(catalog['fields']['m_vec'+axis]['path'])for axis in'XY'};changes=[]
        expected={(r['tick'],tuple(r['field_path'])):r['value']['value']for r in schedule}
        for identity,left in before.items():
            right=after[identity]
            if left==right:continue
            io.require(left['tick']in LABELS and tuple(left['field_path'])in allowed and
                {k:v for k,v in left.items()if k!='value'}=={k:v for k,v in right.items()if k!='value'},'Unexpected non-position source change')
            got=typed(right['value'],'F32');io.require(f32(got)==expected[identity],'Exact no-scale position write required')
            changes.append(dict(tick=left['tick'],path=left['field_path'],before=left['value'],after=right['value']))
        io.require(changes and event_rows(variant)==event_list,'Source effects/events must remain unchanged')
        old_frames=list(wire.frames(Path(source['path']).read_bytes()));new_frames=list(wire.frames(variant.read_bytes()))
        io.require(len(old_frames)==len(new_frames)and all((x[1]&~64,x[2])==(y[1]&~64,y[2])for x,y in zip(old_frames,new_frames)),'Frame kinds or clocks changed')
        changed_frames=[x[2]for x,y in zip(old_frames,new_frames)if x[4]!=y[4]];io.require(set(changed_frames)<=set(LABELS+[460]),'Changes outside scheduled frames')
        input_audits[role]=dict(scale=scale,source=pin_demo(variant),schedule=io.pin(sp),changes=changes,all_other_resident_fields_unchanged=True,events_unchanged=True,changed_frame_labels=changed_frames)
        variants[role]=variant
        print(role+' input audited',flush=True)
    outputs={};conversions={}
    for role,demo in [('baseline',Path(source['path'])),*variants.items(),('baseline_repeat',Path(source['path']))]:
        prepared,adapt=(normalize_r22 if role.startswith('baseline')else normalize_opening)(demo.read_bytes())
        ip=a.out/(role+'-prepared.dem');ip.write_bytes(prepared);op=a.out/(role+'-converted.dem')
        run=subprocess.run([str(exe),'upgrade',str(ip),'-o',str(op),'--threads','4','--full-check','-v'],capture_output=True,cwd=a.out,timeout=1200)
        (a.out/(role+'-conversion.log')).write_bytes(run.stdout+run.stderr);io.require(run.returncode==0,'Conversion failed: '+role)
        io.require(event_rows(op)==event_list,'Converted source events differ');outputs[role]=op;conversions[role]=dict(prepared=pin_demo(ip),output=pin_demo(op),normalization=adapt)
    io.require(outputs['baseline'].read_bytes()==outputs['baseline_repeat'].read_bytes(),'Same-input conversion must reproduce exactly')
    mapping=ResourceIndexMap.current();decoded={}
    for role in('baseline','held_xy','double_xy'):
        rows=fields(outputs[role]);decoded[role]=[dict(label=t,**snapshot([r for r in rows if r['tick']==t],mapping))for t in CHECK]
    comparisons={}
    for role in('held_xy','double_xy'):
        rows=[]
        for base,other in zip(decoded['baseline'],decoded[role]):
            rows.append(dict(label=base['label'],payload_changed=base['payload_hex']!=other['payload_hex'],topology_changed=base['topology_hex']!=other['topology_hex'],
                samples_changed=base['samples']!=other['samples'],blends_changed=base['blend_fields']!=other['blend_fields']))
        comparisons[role]=dict(rows=rows,payload_changed_labels=sum(r['payload_changed']for r in rows),sampler_changed_labels=sum(r['samples_changed']for r in rows),
            topology_changed_labels=sum(r['topology_changed']for r in rows),blend_changed_labels=sum(r['blends_changed']for r in rows))
    io.require(pin_demo(source['path'])==source and io.pin(a.catalog)==cr and io.pin(a.writer)==writer and io.pin(exe)==converter,'Pinned experiment input changed')
    result=dict(schema='external-motion-dependency.v1',producer=io.pin(__file__),catalog=cr,source=source,writer=writer,reader=reader,converter=converter,
        labels=LABELS,check_labels=CHECK,anchor_label=427,anchor_position=anchor,source_fields_observed=len(original),inputs=input_audits,conversions=conversions,
        baseline_repeat_entire_file_identical=True,context=dict(mapping.context(2),recipe_version=2),resource_map=mapping.reference,decoded=decoded,comparisons=comparisons,
        query_definitions=definitions,all_task_vectors_round_trip=True,original_source_unchanged=True,native_run=False,production_repair=False,conversion_qualified=False)
    path=a.out/'comparison.json';path.write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(dict(report=io.pin(path),results={k:{n:v for n,v in r.items()if n!='rows'}for k,r in comparisons.items()})))

if __name__=='__main__':main()
