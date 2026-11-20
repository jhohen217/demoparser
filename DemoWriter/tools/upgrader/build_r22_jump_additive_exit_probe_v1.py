"""Test the stock jump-start additive composition after a completed r22 landing."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .build_grounded_bank_phase_carry_v1 import phase_byte_writes
from .build_phase_carry_window_v1 import audit_window
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_jump_handoff_probes_v1 import GENERIC, LAND_END, RIFLE, edit
from .build_r22_running_phase_carry_probe_v1 import AWP, FIRST, PAWN, SERIAL, STOP, TAKEOFF, read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_state_deltas_v1 import expand, verify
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


def fade_grounded_landing(recipe, clips, tick, context):
    """Fade only the full landing additive ahead of the direct jump start."""
    topology, payload, _, fields = recipe
    tasks = decode(topology, payload, context)['tasks']
    generic, = (i for i, name in clips.items() if name == GENERIC)
    rifle, = (i for i, name in clips.items() if name == RIFLE)
    blend, additive, aim, snap = tasks[-4:]
    io.require(blend['type_id'] == 7 and blend['dependencies'] == [generic, rifle]
               and additive['type_id'] == 8 and additive['dependencies'][1:] == [blend['index']]
               and aim['type_id'] == 14 and aim['dependencies'] == [additive['index']]
               and snap['type_id'] == 5 and snap['dependencies'] == [aim['index']],
               'Expected grounded nested landing contribution')
    layer = f"task{additive['index']}.blend"
    field = fields[layer + '.weight_raw8']
    io.require(FIRST < tick < TAKEOFF and field['raw'] == 255 and fields[layer + '.has_mask']['raw'] == 0
               and fields[f"task{blend['index']}.blend.has_mask"]['raw'] == 0,
               'Expected full unmasked landing additive within the pre-takeoff fade')
    remaining = Fraction(TAKEOFF-1-tick, TAKEOFF-1-FIRST)
    output, changed = edit(recipe, field, round(255 * remaining**2 * (3-2*remaining)), context)
    return output, [changed]


def completed_draw_weight(recipe, clips, context):
    topology, payload, _, fields = recipe
    tasks = decode(topology, payload, context)['tasks']
    sampler, = (i for i, name in clips.items() if name == 'draw_awp')
    blend, = (task for task in tasks if task['type_id'] == 10 and task['dependencies'][1:] == [sampler])
    key = f"task{blend['index']}.blend"
    io.require(fields[key+'.has_mask']['raw'] == 1 and fields[key+'.weight_raw8']['raw'] > 0,
               'Expected active masked AWP draw layer')
    return fields[f'task{sampler}.sample.normalized_time_raw16']['raw'], fields[key+'.weight_raw8']


def fade_completed_draw(recipe, clips, tick, initial_weight, context):
    phase, weight = completed_draw_weight(recipe, clips, context)
    io.require(FIRST < tick < STOP and phase == 65535 and 0 < weight['raw'] <= initial_weight,
               'Expected terminal draw sample within its recorded exit')
    remaining = Fraction(max(0, TAKEOFF-1-tick), TAKEOFF-1-FIRST)
    desired = round(initial_weight * remaining**2 * (3-2*remaining))
    io.require(desired < weight['raw'], 'The trial must only shorten the recorded draw fade')
    return edit(recipe, weight, desired, context)


def check_grounded_source(base, start, *, exact_equip=False):
    catalog_ref, catalog = document(base['original_catalog']['path'])
    actor_ref, actor = document(base['original_actor']['path'])
    io.require(catalog_ref == base['original_catalog'] and actor_ref == base['original_actor']
               and catalog['source'] == base['source'] == pin_demo(base['source']['path'])
               and actor['actor']['pawn_wire'] == PAWN | (SERIAL << 14)
               and any(row['catalog'] == actor_ref for row in catalog['actors']),
               'Exact original source and pawn generation required')
    clocks = [(row['label'], row['server_tick']) for row in catalog['clock']]
    verify(actor['records'], clocks, actor['source_digest'], actor['samples'])
    observed = {tick: row for tick, _, row in expand(actor['records'], clocks)
                if (3875 if exact_equip else start) <= tick <= LAND_END}
    if exact_equip:
        io.require(list(observed) == list(range(3875, LAND_END+1)) and observed[3875]['m_hActiveWeapon'] != AWP
                   and all(row['m_iHealth'] > 0 and row['m_lifeState'] == 0 and row['m_hActiveWeapon'] == AWP
                           for tick, row in observed.items() if tick >= 3876),
                   'Exact source equip at 3876 and uninterrupted held AWP required')
        observed = {tick: row for tick, row in observed.items() if tick >= start}
    io.require(list(observed) == list(range(start, LAND_END+1)) and all(
        row['m_iHealth'] > 0 and row['m_lifeState'] == 0 and row['m_hActiveWeapon'] == AWP
        and bool(row['m_fFlags'] & 1) == (tick < TAKEOFF) for tick, row in observed.items()),
        'Exact same-weapon grounded approach and airborne source labels required')
    return [catalog_ref, actor_ref]


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('idle-base','writer','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--grounded-landing-fade', action='store_true',
                      help='Test the existing direct jump start after fading the landing additive before takeoff')
    mode.add_argument('--completed-draw-fade', action='store_true',
                      help='Test a faster exit for the completed masked draw layer before the direct jump start')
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
    restore = args.grounded_landing_fade or args.completed_draw_fade
    start = FIRST+1 if restore else TAKEOFF
    first_export = FIRST if args.completed_draw_fade else start
    source_admission = check_grounded_source(base, start, exact_equip=args.completed_draw_fade) if restore else []
    args.out.mkdir()
    export=args.out/'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')),'pose',parent['path'],'--entity',str(PAWN),
                    '--from',str(first_export),'--to',str(LAND_END),'--output',str(export)],
                   check=True,capture_output=True,timeout=180)
    with export.open(newline='',encoding='utf8') as file:
        rows=list(csv.DictReader(file))
    io.require([int(r['tick']) for r in rows]==list(range(first_export,LAND_END+1))
               and all(r['life_state']=='0' and int(r['active_weapon_handle'])==AWP
                       and bool(int(r['flags'])&1)==(int(r['tick'])<TAKEOFF) for r in rows),
               'Exact ground state and held AWP required')
    if args.completed_draw_fade:
        phase, bound = completed_draw_weight(*read_recipe(rows.pop(0), mapping), context)
        io.require(0 < phase < 65535, 'The original draw must finish after the unedited bank-change packet')
        initial_weight = bound['raw']
    end_recipe, end_clips=read_recipe(rows[-1],mapping)
    io.require(not any(c.startswith('jump_additive_land') for c in end_clips.values())
               and 'jump_additive_start_rifle' in end_clips.values(), 'Natural completed landing exit required')
    before,after,writes,changes=[],[],[],[]
    changed_bytes = set()
    for row in rows[:-1]:
        tick=int(row['tick'])
        recipe,clips=read_recipe(row,mapping)
        topology,old,_,_=recipe
        new, edits = old, []
        if tick >= TAKEOFF:
            new, edits = replace_mix(topology,old,clips,context)
        elif args.grounded_landing_fade:
            new, edits = fade_grounded_landing(recipe, clips, tick, context)
        if args.completed_draw_fade:
            if tick < STOP:
                stream = decode(topology, new, context)['payload']
                fields = {field['name']: field for field in stream['fields']}
                new, draw_edit = fade_completed_draw((topology, new, stream, fields), clips, tick,
                                                     initial_weight, context)
                edits.append(draw_edit)
            else:
                io.require('draw_awp' not in clips.values(), 'Recorded draw layer must have exited')
        cell=dict(tick=tick,pawn=PAWN,serial=SERIAL,slot=int(row['slot']),topology=topology)
        before.append(dict(cell,payload=old));after.append(dict(cell,payload=new))
        changes.append(dict(tick=tick,fields=edits))
        if restore:
            cells, changed_bytes = phase_byte_writes(old, new, changed_bytes)
        else:
            cells = [(i, byte) for i, byte in enumerate(new) if byte != old[i]]
        writes.extend(dict(tick=tick,entity_index=PAWN,class_id=pawn_class,serial=SERIAL,
                           field_path=[9,33,i],value=dict(type='u32',value=v)) for i,v in cells)
    if restore:
        topology, payload, _, _ = end_recipe
        restored = dict(tick=LAND_END, pawn=PAWN, serial=SERIAL, slot=int(rows[-1]['slot']),
                        topology=topology, payload=payload)
        before.append(restored)
        after.append(restored)
        cells, _ = phase_byte_writes(payload, payload, changed_bytes)
        writes.extend(dict(tick=LAND_END, entity_index=PAWN, class_id=pawn_class, serial=SERIAL,
                           field_path=[9,33,i], value=dict(type='u32', value=byte)) for i,byte in cells)
    schedule=args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes),indent=2)+'\n',encoding='utf8')
    candidate=args.out/'candidate.dem'
    run=subprocess.run([wr['path'],'--replace-existing-delta-writes','--allow-create-writes',
                        parent['path'],str(schedule),str(candidate)],capture_output=True,timeout=180)
    (args.out/'writer.log').write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    audit=audit_window(tools,Path(parent['path']),candidate,before,after,pawn_class,PAWN,start,LAND_END,args.out,
                       verify_restoration=restore)
    tools.check_unchanged()
    io.require(pin_demo(parent['path'])==parent and io.pin(args.idle_base)==ref
               and io.pin(args.writer)==wr and io.pin(DEFAULT_PROFILE)==mp
               and all(io.pin(item['path']) == item for item in source_admission), 'Inputs changed')
    out=dict(schema='r22-jump-additive-exit-probe.v1',producer=io.pin(__file__),parent=parent,idle_base=ref,
             candidate=pin_demo(candidate),source=base['source'],first=start,stop=LAND_END,
             changes=changes,checks=audit,writer=wr,map=mp,schedule=io.pin(schedule),
             temporary_pose=io.pin(export),diagnostic_only=True)
    if args.grounded_landing_fade:
        out.update(grounded_landing_fade=True, source_admission=source_admission)
    if args.completed_draw_fade:
        out.update(completed_draw_fade=True, source_admission=source_admission, source_equip=3876,
                   original_draw_exit=STOP, initial_draw_weight=initial_weight)
    path=args.out/'result.json'
    path.write_text(json.dumps(out,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(io.pin(path))


if __name__=='__main__':
    main()
