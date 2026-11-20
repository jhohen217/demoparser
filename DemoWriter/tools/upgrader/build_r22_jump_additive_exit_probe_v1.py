"""Test the stock jump-start additive composition after a completed r22 landing."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .build_phase_carry_window_v1 import audit_window
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_jump_handoff_probes_v1 import LAND_END, RIFLE, edit
from .build_r22_running_phase_carry_probe_v1 import AWP, PAWN, SERIAL, TAKEOFF, read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def replace_mix(topology, payload, clips, context):
    tasks=decode(topology,payload,context)['tasks']
    jump,=[i for i,name in clips.items() if name=='jump_additive_start_rifle']
    land,=[i for i,name in clips.items() if name==RIFLE]
    inner,outer=tasks[jump+1:jump+3]
    io.require(inner['type_id']==7 and inner['dependencies'][1:]==[jump]
               and outer['type_id']==8 and outer['dependencies'][1:]==[inner['index']],
               'Expected landing-to-jump blend nested under the additive task')
    stack=[inner['dependencies'][0]]
    while stack:
        node=stack.pop()
        if node==land:
            break
        stack.extend(tasks[node]['dependencies'])
    else:
        raise ValueError('Landing sampler must be under the outgoing additive branch')

    def layer(data, task):
        stream=decode(topology,data,context)['payload']
        fields={f['name']:f for f in stream['fields']}
        return (topology,data,stream,fields),fields[f"task{task['index']}.blend.weight_raw8"]

    before,field=layer(payload,inner)
    weight=field['raw']
    io.require(0<weight<255 and layer(payload,outer)[1]['raw']==255,
               'Partially blended jump start under a fully weighted additive required')
    interim,first=edit(before,field,255,context)
    last,field=layer(interim,outer)
    result,second=edit(last,field,weight,context)
    return result,[first,second]


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('idle-base','writer','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv)
    fresh_directory(args.out)
    ref,base=io.document(args.idle_base)
    parent=pin_demo(base['candidate']['path'])
    io.require(base['schema']=='r22-jump-handoff-probe.v1' and base['mode']=='idle-blend'
               and base['candidate']==parent and base['source_landing']==3921 and base['source_takeoff']==TAKEOFF
               and base['checks']['events_preserved']==768, 'Exact source-bound idle-blend diagnostic required')
    wr=io.pin(args.writer)
    mp,definition=io.document(DEFAULT_PROFILE)
    io.require((wr['sha256'],mp['sha256'])==(WRITER_SHA256,MAP_SHA256), 'Reviewed writer and resource map required')
    mapping,tools=ResourceIndexMap(definition),Toolset()
    context=dict(mapping.context(2),recipe_version=2)
    classes,_=class_and_packet_index(parent['path'])
    pawn_class=classes['CCSPlayerPawn']
    args.out.mkdir()
    export=args.out/'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',parent['path'],'--entity',str(PAWN),
                    '--from',str(TAKEOFF),'--to',str(LAND_END),'--output',str(export)],
                   check=True,capture_output=True,timeout=180)
    with export.open(newline='',encoding='utf8') as file:
        rows=list(csv.DictReader(file))
    io.require([int(r['tick']) for r in rows]==list(range(TAKEOFF,LAND_END+1))
               and all(r['life_state']=='0' and int(r['active_weapon_handle'])==AWP and not(int(r['flags'])&1)
                       for r in rows), 'Exact airborne phase with the same AWP required')
    _, end_clips=read_recipe(rows[-1],mapping)
    io.require(not any(c.startswith('jump_additive_land') for c in end_clips.values())
               and 'jump_additive_start_rifle' in end_clips.values(), 'Natural completed landing exit required')
    before,after,writes,changes=[],[],[],[]
    for row in rows[:-1]:
        tick=int(row['tick'])
        recipe,clips=read_recipe(row,mapping)
        topology,old,_,_=recipe
        new,edits=replace_mix(topology,old,clips,context)
        cell=dict(tick=tick,pawn=PAWN,serial=SERIAL,slot=int(row['slot']),topology=topology)
        before.append(dict(cell,payload=old));after.append(dict(cell,payload=new))
        changes.append(dict(tick=tick,fields=edits))
        writes.extend(dict(tick=tick,entity_index=PAWN,class_id=pawn_class,serial=SERIAL,
                           field_path=[9,33,i],value=dict(type='u32',value=v))
                      for i,v in enumerate(new) if v!=old[i])
    schedule=args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes),indent=2)+'\n',encoding='utf8')
    candidate=args.out/'candidate.dem'
    run=subprocess.run([wr['path'],'--replace-existing-delta-writes','--allow-create-writes',
                        parent['path'],str(schedule),str(candidate)],capture_output=True,timeout=180)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    audit=audit_window(tools,Path(parent['path']),candidate,before,after,pawn_class,PAWN,TAKEOFF,LAND_END,args.out)
    tools.check_unchanged()
    io.require(pin_demo(parent['path'])==parent and io.pin(args.idle_base)==ref
               and io.pin(args.writer)==wr and io.pin(DEFAULT_PROFILE)==mp, 'Inputs changed')
    out=dict(schema='r22-jump-additive-exit-probe.v1',producer=io.pin(__file__),parent=parent,idle_base=ref,
             candidate=pin_demo(candidate),source=base['source'],first=TAKEOFF,stop=LAND_END,
             changes=changes,checks=audit,writer=wr,map=mp,schedule=io.pin(schedule),
             temporary_pose=io.pin(export),diagnostic_only=True)
    path=args.out/'result.json'
    path.write_text(json.dumps(out,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(io.pin(path))


if __name__=='__main__':
    main()
