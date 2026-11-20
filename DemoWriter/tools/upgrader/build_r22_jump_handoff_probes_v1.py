"""Isolate the landing sampler clock and idle blend in the r22 AWP jump."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .build_phase_carry_window_v1 import audit_window
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_running_phase_carry_probe_v1 import AWP, FIRST, PAWN, SERIAL, STOP, TAKEOFF, read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


LAND, LAND_END = 3921, 3974
GENERIC, RIFLE = 'jump_additive_land', 'jump_additive_land_rifle'
CATALOG_SHA = '1B888014C24E6D57FC21998E9577A85631C090DDE45DB0E38FF718ABC2491384'


def phases(recipe, clips):
    return {name:recipe[3][f'task{i}.sample.normalized_time_raw16']
            for i,name in clips.items() if name in (GENERIC,RIFLE)}


def edit(recipe, field, value, context):
    topology, original, stream, _ = recipe
    io.require(encode_fields(stream)==original and value!=field['raw'], 'Exact editable source field required')
    observed = dict(field, after=value)
    field['raw'] = value
    edited = encode_fields(stream)
    mask = ((1 << field['width'])-1) << field['offset']
    delta = int.from_bytes(original,'little') ^ int.from_bytes(edited,'little')
    io.require(len(edited)==len(original) and delta and not (delta & ~mask)
               and decode(topology,edited,context)['payload']==stream, 'Only the selected field may change')
    return edited, observed


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('carry','catalog','writer','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--mode',choices=('landing-phase','idle-blend'),required=True)
    args=parser.parse_args(argv)
    fresh_directory(args.out)
    carry_ref, carry=io.document(args.carry)
    catalog_ref, catalog=document(args.catalog)
    writer, (map_ref,map_doc)=io.pin(args.writer),io.document(DEFAULT_PROFILE)
    parent=pin_demo(carry['candidate']['path'])
    io.require(parent==carry['candidate'] and carry['schema']=='r22-steady-run-phase-carry-probe.v1'
               and [carry[k] for k in ('pawn','first','takeoff','stop')]==[PAWN,FIRST,TAKEOFF,STOP]
               and carry['checks']['events_preserved']==768, 'Exact audited r22 phase-carry parent required')
    io.require((catalog_ref['sha256'],writer['sha256'],map_ref['sha256'])==(CATALOG_SHA,WRITER_SHA256,MAP_SHA256)
               and pin_demo(catalog['source']['path'])==catalog['source'], 'Exact original source and tools required')
    entry, = [row for row in catalog['actors'] if row['actor']['pawn']==PAWN]
    actor_ref,actor=document(entry['catalog']['path'])
    io.require(actor_ref==entry['catalog'] and actor['actor']['pawn_wire']==PAWN|(SERIAL<<14),
               'Exact original pawn generation required')
    clocks=[(row['label'],row['server_tick']) for row in catalog['clock']]
    verify(actor['records'],clocks,actor['source_digest'],actor['samples'])
    source={tick:v for tick,_,v in expand(actor['records'],clocks) if LAND-1<=tick<=LAND_END}
    io.require(list(source)==list(range(LAND-1,LAND_END+1)) and all(
        bool(v['m_fFlags']&1)==(LAND<=tick<TAKEOFF) and v['m_hActiveWeapon']==AWP and
        v['m_lifeState']==0 and v['m_iHealth']>0 for tick,v in source.items()),
        'Dense original AWP landing and next takeoff required')
    mapping,tools=ResourceIndexMap(map_doc),Toolset()
    context=dict(mapping.context(2),recipe_version=2)
    classes,_=class_and_packet_index(parent['path'])
    pawn_class=classes['CCSPlayerPawn']
    args.out.mkdir()
    temporary=args.out/'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',parent['path'],'--entity',str(PAWN),
                    '--from',str(LAND-1),'--to',str(LAND_END),'--output',str(temporary)],
                   check=True,capture_output=True,timeout=180)
    with temporary.open(newline='',encoding='utf8') as file:
        rows={int(row['tick']):row for row in csv.DictReader(file)}
    io.require(list(rows)==list(source) and all(row['life_state']=='0' and int(row['active_weapon_handle'])==AWP
               and bool(int(row['flags'])&1)==bool(source[tick]['m_fFlags']&1) for tick,row in rows.items()),
               'Exact source/candidate flags and held handle required')
    recipes={tick:read_recipe(row,mapping) for tick,row in rows.items()}
    launch=phases(*recipes[LAND]);previous=phases(*recipes[FIRST-1]);switch=phases(*recipes[FIRST])
    io.require(not phases(*recipes[LAND-1]) and launch[GENERIC]['raw']==1617
               and previous[GENERIC]['raw']==56591 and set(previous)=={GENERIC}
               and {k:v['raw'] for k,v in switch.items()}=={GENERIC:58208,RIFLE:1617}
               and not phases(*recipes[LAND_END]), 'One source-grounded landing and a delayed variant restart required')
    start,end=(FIRST,LAND_END) if args.mode=='landing-phase' else (TAKEOFF,STOP)
    before,after,writes,changes=[],[],[],[]
    for tick in range(start,end):
        recipe,clips=recipes[tick]
        topology,original,_,fields=recipe
        if args.mode=='landing-phase':
            clocks_by_clip=phases(recipe,clips)
            field=clocks_by_clip[RIFLE]
            value=min(65535,field['raw']+previous[GENERIC]['raw'])
            if GENERIC in clocks_by_clip:
                io.require(value==clocks_by_clip[GENERIC]['raw'], 'Landing clocks disagree before generic sampler exits')
        else:
            tasks=decode(topology,original,context)['tasks']
            field=fields['task6.blend.weight_raw8']
            io.require(clips[5]=='idle_rifle' and tasks[6]['type_id']==7 and tasks[6]['dependencies']==[4,5]
                       and tasks[10]['type_id']==7 and tasks[10]['dependencies']==[6,9]
                       and field['raw']==20*(tick-TAKEOFF+1), 'Exact additional idle blend required')
            value=0
        edited,change=edit(recipe,field,value,context)
        cell=dict(pawn=PAWN,serial=SERIAL,tick=tick,slot=int(rows[tick]['slot']),topology=topology)
        before.append(dict(cell,payload=original))
        after.append(dict(cell,payload=edited))
        changes.append(dict(tick=tick,field=change))
        writes.extend(dict(tick=tick,entity_index=PAWN,class_id=pawn_class,serial=SERIAL,
                           field_path=[9,33,i],value=dict(type='u32',value=value))
                      for i,value in enumerate(edited) if value!=original[i])
    schedule=args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes),indent=2)+'\n',encoding='utf8')
    candidate=args.out/'candidate.dem'
    result=subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',
                           parent['path'],str(schedule),str(candidate)],capture_output=True,timeout=180)
    (args.out/'writer.log').write_bytes(result.stdout+result.stderr)
    result.check_returncode()
    checks=audit_window(tools,Path(parent['path']),candidate,before,after,pawn_class,PAWN,start,end,args.out)
    tools.check_unchanged()
    io.require(pin_demo(parent['path'])==parent and io.pin(args.carry)==carry_ref
               and io.pin(args.catalog)==catalog_ref and io.pin(actor_ref['path'])==actor_ref
               and io.pin(args.writer)==writer and io.pin(DEFAULT_PROFILE)==map_ref, 'Inputs changed')
    report=dict(schema='r22-jump-handoff-probe.v1',producer=io.pin(__file__),mode=args.mode,
                carry=carry_ref,parent=parent,candidate=pin_demo(candidate),source=catalog['source'],
                original_catalog=catalog_ref,original_actor=actor_ref,source_landing=LAND,source_takeoff=TAKEOFF,
                changed_labels=list(range(start,end)),last_edited_subtree_exit=end,changes=changes,
                checks=checks,writer=writer,map=map_ref,schedule=io.pin(schedule),
                temporary_pose=io.pin(temporary),diagnostic_only=True)
    path=args.out/'result.json'
    path.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(io.pin(path),flush=True)


if __name__=='__main__':
    main()
