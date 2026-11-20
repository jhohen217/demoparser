"""Test source-timed r22 jump samplers while preserving the verified blend structure."""

import argparse
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .build_grounded_bank_phase_carry_v1 import phase_byte_writes
from .build_phase_carry_window_v1 import audit_window
from .build_r22_jump_handoff_probes_v1 import edit
from .build_r22_running_phase_carry_probe_v1 import AWP, PAWN, SERIAL, TAKEOFF, read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


JUMP_BODY = ('jump_n_rifle', 'jump_e_rifle')
BODY_CLIP = re.compile(r'jump_(?:n|ne|e|se|s|sw|w|nw|stand)_rifle')
JUMP_START = 'jump_additive_start_rifle'
SATURATED = 65535
STOP = 4000


def jump_offsets(fraction, first_clocks):
    io.require(0 < fraction < 1 and first_clocks.keys() == {*JUMP_BODY, JUMP_START}
               and first_clocks[JUMP_BODY[0]] == first_clocks[JUMP_BODY[1]]
               and all(0 < clock < SATURATED for clock in first_clocks.values()),
               'One fractional press and the first full-tick jump sampler clocks required')
    return {name: round(fraction * clock) for name, clock in first_clocks.items()}


def retime(recipe, clips, offsets, context):
    topology, payload, stream, fields = recipe
    io.require(encode_fields(stream) == payload, 'Exact original jump payload round-trip required')
    mask, changes = 0, []
    for index, name in clips.items():
        if name not in offsets:
            continue
        field = fields[f'task{index}.sample.normalized_time_raw16']
        if field['raw'] == SATURATED:
            continue
        offset = offsets[name]
        io.require(field['width'] == 16 and 0 < offset < field['raw'], 'Positive fractional sampler correction required')
        new = field['raw'] - offset
        changes.append(dict(field, clip=name, after=new))
        mask |= 65535 << field['offset']
        field['raw'] = new
    output = encode_fields(stream)
    difference = int.from_bytes(payload, 'little') ^ int.from_bytes(output, 'little')
    io.require(changes and difference and not difference & ~mask and len(output) == len(payload)
               and decode(topology, output, context)['payload'] == stream, 'Only jump sampler clocks may change')
    return output, changes


def jump_blend_fields(recipe, clips, context):
    """Find the rising whole-body blend and the direct jump-start additive."""
    topology, payload, _, fields = recipe
    tasks = decode(topology, payload, context)['tasks']
    start, = (index for index, clip in clips.items() if clip == JUMP_START)

    def weight(task):
        key = f"task{task['index']}.blend"
        io.require(fields[key+'.has_mask']['raw'] == 0, 'Jump mix must be unmasked')
        return fields[key+'.weight_raw8']

    nested = [task for task in tasks if task['type_id'] == 7 and task['dependencies'][1:] == [start]]
    if nested:
        mix, = nested
        io.require(weight(mix)['raw'] == 255, 'Outgoing landing branch must already be bypassed')
        start = mix['index']
    additive, = (task for task in tasks if task['type_id'] == 8 and task['dependencies'][1:] == [start])
    selected = {'additive': weight(additive)}
    jump_subtrees, contains_jump = set(), set()
    for task in tasks:
        index, dependencies = task['index'], task['dependencies']
        if task['type_id'] == 1 and BODY_CLIP.fullmatch(clips[index]):
            jump_subtrees.add(index)
            contains_jump.add(index)
        if task['type_id'] == 7:
            left, right = dependencies
            if left in jump_subtrees and right in jump_subtrees:
                jump_subtrees.add(index)
            elif left not in contains_jump and right in jump_subtrees:
                io.require('body' not in selected, 'One ground-to-jump blend required')
                selected['body'] = weight(task)
        if contains_jump.intersection(dependencies):
            contains_jump.add(index)
    return selected


def shifted_blend(weight, previous, fraction):
    io.require(0 <= previous <= weight <= 255 and 0 < fraction < 1,
               'One observed increasing blend interval required')
    return round(weight - (weight-previous)*fraction)


def time_blends(recipe, clips, prior, fraction, tick, context):
    topology, payload, _, _ = recipe
    targets = jump_blend_fields(recipe, clips, context)
    io.require(('body' in targets) == (tick < TAKEOFF+6), 'Expected six published whole-body jump weights')
    if tick == TAKEOFF+6:
        # The source body has exited. Its last observed step must still
        # reach full weight before the topology drops the ground branch.
        penultimate, last = prior['body']
        next_full = last + (last-penultimate)*(1-fraction)
        io.require(next_full >= 255, 'Delayed body fade must complete before the ground branch exits')
    changes = []
    for name, field in targets.items():
        raw = field['raw']
        previous = prior.get(name, (0, 0))[1]
        value = shifted_blend(raw, previous, fraction)
        prior[name] = (previous, raw)
        if raw == value:
            continue
        stream = decode(topology, payload, context)['payload']
        fields = {cell['name']: cell for cell in stream['fields']}
        payload, change = edit((topology, payload, stream, fields), fields[field['name']], value, context)
        changes.append(dict(change, blend=name))
    return payload, changes


def source_press(source, witness):
    exporter = witness['exporter']
    io.require(witness['source'] == source and io.pin(exporter['path']) == exporter
               and pin_demo(source['path']) == source, 'Pinned original command exporter and demo required')
    raw = subprocess.check_output([exporter['path'], source['path'], str(PAWN), '3945', '3974',
                                   '--pawn-handle', str(PAWN | (SERIAL << 14))], timeout=120)
    io.require(len(raw) < 2*1024**2 and hashlib.sha256(raw).hexdigest().upper() == witness['raw_export_sha256'],
               'Original command window differs from its witness')
    data = json.loads(raw)
    io.require(data['selected_command_count'] == 30 and not data['missing_ticks'] and not data['duplicate_ticks']
               and not data['decode_failures_before_or_within_window']
               and not data['unbased_commands_before_or_within_window'] and data['identity_proof']['serial'] == SERIAL,
               'Dense exact-generation source commands required')
    presses = [(row['demo_tick'], row['wrapper']['server_tick_executed'], Fraction(step['when']))
               for row in data['commands'] for step in row['usercmd']['base']['subtick_moves']
               if step['button'] == 2 and step['pressed']]
    (label, server, fraction), = presses
    io.require(label == TAKEOFF and 0 < fraction < 1, 'A single in-tick jump press at takeoff required')
    return server, fraction


def source_airborne(base, witness, server):
    catalog_ref, catalog = document(base['original_catalog']['path'])
    actor_ref, actor = document(base['original_actor']['path'])
    io.require(catalog_ref == base['original_catalog'] == witness['source_catalog']
               and actor_ref == base['original_actor'] and catalog['source'] == witness['source']
               and actor['actor']['pawn_wire'] == PAWN | (SERIAL << 14)
               and any(item['catalog'] == actor_ref for item in catalog['actors']),
               'Exact source actor and packet-clock references required')
    clocks = [(row['label'], row['server_tick']) for row in catalog['clock']]
    verify(actor['records'], clocks, actor['source_digest'], actor['samples'])
    state = {label: value for label, _, value in expand(actor['records'], clocks) if TAKEOFF-1 <= label <= STOP}
    io.require(dict(clocks)[TAKEOFF] == server and list(state) == list(range(TAKEOFF-1, STOP+1))
               and all(value['m_iHealth'] > 0 and value['m_lifeState'] == 0 and value['m_hActiveWeapon'] == AWP
                       and bool(value['m_fFlags'] & 1) == (label < TAKEOFF) for label, value in state.items()),
               'Source press, takeoff and uninterrupted airborne AWP must agree')
    return [catalog_ref, actor_ref]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('direct-jump-build', 'source-commands', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--time-blends', action='store_true',
                        help='Test the same source clock on the body and additive fade weights')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    direct_ref, direct = io.document(args.direct_jump_build)
    cmd_ref, witness = io.document(args.source_commands)
    base_ref, base = io.document(direct['idle_base']['path'])
    writer, schedule = direct['writer'], direct['schedule']
    io.require(direct['schema'] == 'r22-jump-additive-exit-probe.v1' and direct['first'] == TAKEOFF
               and direct['checks']['events_preserved'] == 768 and base_ref == direct['idle_base'] == witness['parent']
               and direct['parent'] == base['candidate'] == pin_demo(direct['parent']['path'])
               and all(io.pin(ref['path']) == ref for ref in (writer, schedule)),
               'Exact audited direct jump and command witness required')
    server, fraction = source_press(direct['source'], witness)
    refs = [direct_ref, cmd_ref, base_ref, writer, schedule, witness['exporter'],
            *source_airborne(base, witness, server)]
    mp_ref, raw = io.document(DEFAULT_PROFILE)
    io.require(mp_ref == direct['map'], 'Exact current recipe resource map required')
    mapping, tools = ResourceIndexMap(raw), Toolset()
    context = dict(mapping.context(2), recipe_version=2)
    args.out.mkdir()
    parent = args.out/'direct-jump-reference.dem'
    patch = [writer['path'], '--replace-existing-delta-writes', '--allow-create-writes']
    subprocess.run([*patch, direct['parent']['path'], schedule['path'], str(parent)],
                   check=True, capture_output=True, timeout=180)
    parent_ref = pin_demo(parent)
    io.require(all(parent_ref[key] == direct['candidate'][key] for key in ('bytes', 'sha256')),
               'Rebuilt direct-jump reference differs')
    classes, _ = class_and_packet_index(parent)
    class_id = classes['CCSPlayerPawn']
    export = args.out/'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'pose', str(parent), '--entity', str(PAWN),
                    '--from', str(TAKEOFF-1), '--to', str(STOP), '--output', str(export)],
                   check=True, capture_output=True, timeout=180)
    with export.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(row['tick']) for row in rows] == list(range(TAKEOFF-1, STOP+1))
               and all(row['life_state'] == '0' and int(row['active_weapon_handle']) == AWP
                       and bool(int(row['flags']) & 1) == (int(row['tick']) < TAKEOFF) for row in rows),
               'Dense decoded airborne recipes with the source-held weapon required')
    recipes = [read_recipe(row, mapping) for row in rows]
    io.require(not {*JUMP_BODY, JUMP_START}.intersection(recipes[0][1].values()),
               'Jump clocks must begin at the source press')
    first, clips = recipes[1]
    first_clocks = {name: first[3][f'task{i}.sample.normalized_time_raw16']['raw']
                    for i, name in clips.items() if name in (*JUMP_BODY, JUMP_START)}
    offsets = jump_offsets(fraction, first_clocks)
    before, after, writes, changes, previous_bytes = [], [], [], [], set()
    previous_clocks = {}
    prior_blends = {}
    for row, (recipe, clips) in zip(rows[1:], recipes[1:], strict=True):
        tick = int(row['tick'])
        topology, payload, _, fields = recipe
        identity = dict(tick=tick, pawn=PAWN, serial=SERIAL, slot=int(row['slot']), topology=topology)
        if tick == STOP:
            io.require(not args.time_blends or prior_blends.get('additive') == (255, 255),
                       'The delayed additive fade must finish before the clock release')
            live = {name: fields[f'task{i}.sample.normalized_time_raw16']['raw']
                    for i, name in clips.items() if name in offsets}
            io.require(live.keys() == {JUMP_START} and live[JUMP_START] == SATURATED
                       and previous_clocks[JUMP_START] + first_clocks[JUMP_START] - offsets[JUMP_START] >= SATURATED,
                       'The delayed jump-start clock must also reach saturation at release')
            edited = payload
        else:
            timing_offsets = offsets
            if args.time_blends:
                # Direction choices can change mid-air. Apply the same clock
                # offset to all clips sampling that shared body phase.
                timing_offsets = dict(offsets, **{name: offsets[JUMP_BODY[0]] for name in clips.values()
                                                 if BODY_CLIP.fullmatch(name)})
            edited, edits = retime(recipe, clips, timing_offsets, context)
            clocks = {}
            for change in edits:
                name, raw = change['clip'], change['raw']
                if args.time_blends and BODY_CLIP.fullmatch(name):
                    name = JUMP_BODY[0]
                io.require(clocks.setdefault(name, raw) == raw, 'Each sampler family must share one clock')
            io.require(JUMP_START in clocks, 'Continuous jump-start clock required')
            if tick != TAKEOFF:
                io.require(all(name in previous_clocks and abs(raw-previous_clocks[name]-first_clocks[name]) <= 2
                               for name, raw in clocks.items()), 'Jump samplers must retain their recorded cadence before saturation')
            previous_clocks = clocks
            if args.time_blends and prior_blends.get('additive') != (255, 255):
                stream = decode(topology, edited, context)['payload']
                timed_recipe = (topology, edited, stream, {field['name']: field for field in stream['fields']})
                edited, blend_edits = time_blends(timed_recipe, clips, prior_blends, fraction, tick, context)
                edits.extend(blend_edits)
            changes.append(dict(tick=tick, fields=edits))
        cells, previous_bytes = phase_byte_writes(payload, edited, previous_bytes)
        writes.extend(dict(tick=tick, entity_index=PAWN, class_id=class_id, serial=SERIAL,
                           field_path=[9,33,i], value=dict(type='u32', value=byte)) for i, byte in cells)
        before.append(dict(identity, payload=payload))
        after.append(dict(identity, payload=edited))
    schedule_path, candidate = args.out/'schedule.json', args.out/'candidate.dem'
    schedule_path.write_text(json.dumps(dict(writes=writes), indent=2)+'\n', encoding='utf-8')
    subprocess.run([*patch, str(parent), str(schedule_path), str(candidate)], check=True, capture_output=True, timeout=180)
    checks = audit_window(tools, parent, candidate, before, after, class_id, PAWN, TAKEOFF, STOP, args.out,
                          verify_restoration=True)
    tools.check_unchanged()
    io.require(all(io.pin(ref['path']) == ref for ref in [*refs, mp_ref])
               and pin_demo(parent) == parent_ref and pin_demo(direct['source']['path']) == direct['source'],
               'Source, reference and tool inputs must stay unchanged')
    report = dict(schema='r22-fractional-jump-probe.v1', producer=io.pin(__file__), inputs=refs,
                  source=direct['source'], parent=parent_ref, candidate=pin_demo(candidate), checks=checks,
                  first=TAKEOFF, stop=STOP, source_server_tick=server, jump_press=float(fraction), offsets=offsets,
                  changes=changes, schedule=io.pin(schedule_path), temporary_pose=io.pin(export), diagnostic_only=True)
    if args.time_blends:
        report['time_blends'] = True
    target = args.out/'result.json'
    with target.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(target))


if __name__ == '__main__':
    main()
