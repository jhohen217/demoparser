"""Carry one airborne jump-start clock through changes of stance and weapon clips."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_grounded_bank_phase_carry_v1 import phase_byte_writes
from .build_phase_carry_window_v1 import audit_window
from .build_r22_braking_probes_v1 import WRITER_SHA256
from .build_r22_jump_handoff_probes_v1 import edit
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


STAND = 'jump_additive_start'
STARTS = {
    STAND, 'jump_additive_crouch_start', 'jump_additive_start_rifle', 'jump_additive_crouch_start_rifle',
}


def clock_rate(traces):
    """Require stock samplers to share a clock over the complete observed interval."""
    io.require(len(traces) >= 2 and len(traces[0]) >= 4 and all(trace == traces[0] for trace in traces),
               'Two agreeing stock jump starts are required')
    trace = traces[0]
    rate = Fraction(trace[2], 3)
    io.require(rate > 0 and all(abs(v - round(rate * i)) <= 1 for i,v in enumerate(trace, 1)),
               'Jump-start sampler clock must advance from zero at a common rate')
    return rate


def start_fields(recipe, clips):
    fields = recipe[3]
    return [(clip, fields[f'task{i}.sample.normalized_time_raw16']) for i,clip in clips.items() if clip in STARTS]


def shifted_recipe(recipe, clips, context, age, rate):
    topology, payload, _, _ = recipe
    targets = start_fields(recipe, clips)
    ideal = round(rate*age)
    original = {cell['raw'] for clip,cell in targets if clip == STAND}
    io.require(targets and 0 < ideal < 65535 and len(original) <= 1
               and all(abs(v-ideal) <= 1 for v in original),
               'A live, source-timed jump-start layer is required')
    time = next(iter(original),ideal)
    changes = []
    for clip, field in targets:
        if field['raw'] == time:
            continue
        io.require(0 < field['raw'] < time, 'A reset must lag the original jump clock')
        stream = decode(topology, payload, context)['payload']
        fields = {cell['name']:cell for cell in stream['fields']}
        payload, changed = edit((topology,payload,stream,fields), fields[field['name']], time, context)
        changes.append(dict(clip=clip, **changed))
    return payload, changes


def export(reader, demo, pawn, first, last, path):
    subprocess.run([str(reader),'pose',demo['path'],'--entity',str(pawn),'--from',str(first),'--to',str(last),
                    '--output',str(path)], check=True, capture_output=True, timeout=180)
    with path.open(newline='',encoding='utf-8') as file:
        rows = list(csv.DictReader(file))
    io.require([int(row['tick']) for row in rows] == list(range(first,last+1)), 'Exact consecutive pose rows required')
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('parent','draw-stock','writer','out'):
        p.add_argument('--'+name,type=Path,required=True)
    args = p.parse_args(argv)
    fresh_directory(args.out)
    parent_ref,parent_doc = io.document(args.parent)
    stock_ref,stock_doc = io.document(args.draw_stock)
    bank_ref,bank = io.document(parent_doc['branch']['path'])
    io.require(bank_ref == parent_doc['branch'] == stock_doc['r22'] and parent_doc['publication_delay'] == 1
               and stock_doc['selection'] == 'full' and len(stock_doc['full_matches']) >= 2,
               'Exact source-timed root repair and genuine full draw controls required')
    parent, stock = parent_doc['candidate'], stock_doc['demo']
    recording_ref,recording = io.document(stock_doc['stock']['path'])
    io.require(recording_ref == stock_doc['stock'] and recording['recorded_demo'] == stock
               and recording['owned_process_closed'] and recording['recording_kind'] == 'sourcetv'
               and all(pin_demo(ref['path']) == ref for ref in (parent,stock,bank['source'])),
               'Closed and unchanged demo inputs required')
    writer = io.pin(args.writer)
    io.require(writer['sha256'] == WRITER_SHA256,'Exact indexed field writer required')
    tools = Toolset()
    reader = tools.tool('demo-writer')
    map_ref,raw = io.document(DEFAULT_PROFILE)
    io.require(map_ref in stock_doc['profiles'],'Exact stock resource context required')
    mapping = ResourceIndexMap(raw)
    old_context = dict(mapping.context(2),recipe_version=2)
    stock_context = dict(mapping.context(65539),recipe_version=65539)
    takeoff = bank['first']
    stop = bank['grounded'][0]
    duration = stop-takeoff
    io.require(8 <= duration <= 36,'Bounded continuous airborne epoch required')
    actor_ref,actor = io.document(bank['source_catalog'][1]['path'])
    io.require(actor_ref == bank['source_catalog'][1],'Exact original pawn required')
    pawn,wire = actor['actor']['pawn'],actor['actor']['pawn_wire']
    cls = class_and_packet_index(parent['path'])[0]['CCSPlayerPawn']
    args.out.mkdir()
    branches, exports = [], []
    for label in stock_doc['selected']:
        io.require(label in stock_doc['full_matches'],'Motion and draw-matched controls required')
        control, = (r for r in stock_doc['takeoffs'] if r['takeoff']==label)
        f = args.out/f'temporary-stock-{label}.csv'
        rows = export(reader,stock,recording['local_player']['pawn_index'],label,label+duration-1,f)
        raw_clocks = []
        for row in rows:
            io.require(not int(row['flags'])&1 and int(row['active_weapon_handle'])==control['weapon'],
                       'Stock control must preserve airborne weapon and lifetime')
            data = decode(bytes.fromhex(row['topology_hex']),payload_bytes(row),stock_context)['payload']
            fields = {field['name']:field['raw'] for field in data['fields']}
            used = {fields[key.replace('resource_index','normalized_time_raw16')]
                    for key,index in fields.items() if key.endswith('.sample.resource_index')
                    and Path(mapping.resource_name(index,65539)).stem in STARTS}
            io.require(len(used)==1,'Stock stance and weapon start samplers must share one native clock')
            raw_clocks.append(used.pop())
        branches.append(raw_clocks)
        exports.append(io.pin(f))
    rate = clock_rate(branches)
    f = args.out/'temporary-pose.csv'
    rows = export(reader,parent,pawn,takeoff,stop,f)
    exports.append(io.pin(f))
    io.require(all(row['life_state']=='0' and row['active_weapon_handle']==rows[0]['active_weapon_handle']
                   and bool(int(row['flags'])&1) == (int(row['tick'])==stop) for row in rows),
               'Exact original takeoff, held state and landing required')
    targets, original, edits, schedule = [],[],[],[]
    previous_bytes = set()
    for row in rows[1:]:
        tick = int(row['tick'])
        recipe,clips = read_recipe(row,mapping)
        topology,before,_,_ = recipe
        after = before
        if tick < stop:
            after,changed = shifted_recipe(recipe,clips,old_context,tick-takeoff+1,rate)
            io.require(changed,'Expected one or more delayed jump-start samplers')
            edits.append(dict(tick=tick,fields=changed))
        else:
            io.require(not start_fields(recipe,clips),'Landing must switch away from the completed jump-start clock')
        scope = dict(tick=tick,pawn=pawn,serial=wire>>14,slot=int(row['slot']),topology=topology)
        original.append(dict(scope,payload=before))
        targets.append(dict(scope,payload=after))
        cells,previous_bytes = phase_byte_writes(before,after,previous_bytes)
        schedule.extend(dict(tick=tick,entity_index=pawn,class_id=cls,serial=wire>>14,field_path=[9,33,i],
                             value=dict(type='u32',value=v)) for i,v in cells)
    path,candidate = args.out/'schedule.json',args.out/'candidate.dem'
    path.write_text(json.dumps(dict(writes=schedule),indent=2)+'\n',encoding='utf-8')
    subprocess.run([writer['path'],'--replace-existing-delta-writes','--allow-create-writes',parent['path'],
                    str(path),str(candidate)],check=True,capture_output=True,timeout=180)
    checks = audit_window(tools,Path(parent['path']),candidate,original,targets,cls,pawn,takeoff+1,stop,args.out,
                          verify_restoration=True)
    tools.check_unchanged()
    report = dict(schema='r22-airborne-jump-clock-probe.v1',producer=io.pin(__file__),parent=parent,
                  parent_receipt=parent_ref,bank=bank_ref,stock=stock_ref,resource_map=map_ref,rate=str(rate),
                  original_jump=takeoff,restore=stop,pawn=pawn,stock_clocks=branches,changes=edits,
                  checks=checks,candidate=pin_demo(candidate),writer=writer,schedule=io.pin(path),
                  temporary_pose=exports,diagnostic_only=True)
    out = args.out/'result.json'
    with out.open('x',encoding='utf-8') as file:
        json.dump(report,file,indent=2,allow_nan=False)
        file.write('\n')
    print(io.pin(out))


if __name__ == '__main__':
    main()
