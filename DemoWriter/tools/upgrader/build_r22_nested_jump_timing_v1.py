"""Test source-timed jump blends while retaining an active landing subtree."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .build_grounded_bank_phase_carry_v1 import phase_byte_writes
from .build_phase_carry_window_v1 import audit_window
from .build_r22_braking_probes_v1 import WRITER_SHA256
from .build_r22_fractional_jump_probe_v1 import BODY_CLIP, JUMP_START, shifted_blend
from .build_r22_jump_handoff_probes_v1 import edit
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap

LANDING_CLIPS = {'jump_additive_land_rifle', 'jump_additive_crouch_land_rifle'}
START_CLIPS = {JUMP_START, 'jump_additive_crouch_start_rifle'}
GROUND_FADE_TICKS = 6
LAND_FADE_TICKS = 12
REJOIN_TICKS = 4


def direction_signature(root, tasks, fields, clips):
    task = tasks[root]
    prefix = f'task{root}'
    if task['type_id'] == 1:
        return (
            clips[root], fields[prefix+'.sample.resource_index']['raw'],
            fields[prefix+'.sample.normalized_time_raw16']['raw'],
        )
    io.require(task['type_id'] == 7 and fields[prefix+'.blend.has_mask']['raw'] == 0,
               'Expected unmasked directional jump blend')
    return (
        fields[prefix+'.blend.weight_raw8']['raw'],
        tuple(direction_signature(dep, tasks, fields, clips) for dep in task['dependencies']),
    )


def jump_layers(recipe, clips, context):
    topology, payload, _, fields = recipe
    tasks = decode(topology, payload, context)['tasks']
    leaves, body, mixes = {}, [], []

    def weight(task):
        name = f"task{task['index']}.blend"
        io.require(fields[name+'.has_mask']['raw'] == 0, 'Expected unmasked jump mix')
        return fields[name+'.weight_raw8']

    for task in tasks:
        index, deps = task['index'], task['dependencies']
        leaves[index] = {clips[index]} if index in clips else set().union(*(leaves[dep] for dep in deps))
        if task['type_id'] != 7:
            continue
        left, right = (leaves[dep] for dep in deps)
        if left and right and all(BODY_CLIP.fullmatch(clip) for clip in right) and not all(
            BODY_CLIP.fullmatch(clip) for clip in left
        ):
            body.append(task)
        if left and left <= LANDING_CLIPS and right and right <= START_CLIPS:
            mixes.append(task)
    if len(body) == 2:
        inner, outer = body
        earlier_air, inner_direction = inner['dependencies']
        outgoing_mix, outer_direction = outer['dependencies']
        outgoing = tasks[outgoing_mix]
        io.require(
            outgoing['type_id'] == 7 and outgoing['dependencies'][0] == inner['index']
            and all(clip.startswith('inair_') for clip in leaves[earlier_air])
            and not any(clip.startswith(('jump_', 'inair_')) for clip in leaves[outgoing['dependencies'][1]])
            and direction_signature(inner_direction, tasks, fields, clips)
            == direction_signature(outer_direction, tasks, fields, clips),
            'Expected an outgoing in-air mix with the same directional jump pose',
        )
        weight(inner)
        weight(outgoing)
        body = [outer]
    elif len(body) == 1:
        io.require(not any(BODY_CLIP.fullmatch(clip) for clip in leaves[body[0]['dependencies'][0]]),
                   'Unrecognized outgoing jump contribution')
    io.require(len(body) <= 1 and len(mixes) <= 1, 'Ambiguous incoming jump layers')
    incoming = None
    if mixes:
        mixed, = mixes
        consumers = [task for task in tasks if task['type_id'] == 8 and task['dependencies'][1:] == [mixed['index']]]
        io.require(len(consumers) == 1 and weight(consumers[0])['raw'] == 255,
                   'Preserve the full-strength additive that consumes both landing and start')
        incoming = weight(mixed)
    return (weight(body[0]) if body else None), incoming


def timed_weights(recipe, clips, elapsed, fraction, prior, context, *, rejoin_elapsed=None):
    body, incoming = jump_layers(recipe, clips, context)
    io.require((body is not None) == (elapsed < GROUND_FADE_TICKS) and incoming is not None,
               'Expected continuous landing mix through the ground fade')
    if elapsed == GROUND_FADE_TICKS:
        previous, final = prior['body']
        io.require(final + (final-previous)*(1-fraction) >= 255,
                   'Delayed body envelope cannot outlive the published ground branch')
    topology, payload, _, _ = recipe
    changes = []
    for role, field in (('body', body), ('landing_to_start', incoming)):
        if field is None:
            continue
        original = field['raw']
        previous = prior.get(role, (0, 0))[1]
        delay = fraction
        if rejoin_elapsed is not None:
            # Return both envelopes to the published state before the
            # next independent action (crouch) begins.
            io.require(0 <= elapsed <= rejoin_elapsed, 'Elapsed time must lie within the planned crouch rejoin')
            delay *= Fraction(rejoin_elapsed-elapsed, rejoin_elapsed)
        elif role == 'landing_to_start':
            # The tail rejoins before the packet drops the outgoing landing.
            delay *= min(Fraction(1), Fraction(LAND_FADE_TICKS-1-elapsed, REJOIN_TICKS))
        value = shifted_blend(original, previous, delay) if delay else original
        io.require(original > previous, 'Expected advancing published blend')
        prior[role] = (previous, original)
        if value == original:
            continue
        stream = decode(topology, payload, context)['payload']
        fields = {cell['name']: cell for cell in stream['fields']}
        payload, changed = edit((topology, payload, stream, fields), fields[field['name']], value, context)
        changes.append(dict(changed, blend=role))
    return payload, changes


def confirm_source(source, exporter, cohort, edge):
    cat_ref, catalog = document(cohort['source_catalog']['path'])
    actor_ref, actor = document(next(item['catalog']['path'] for item in catalog['actors']
                                     if item['actor']['pawn'] == edge['pawn']))
    pawn, label, wire = (edge[key] for key in ('pawn', 'label', 'wire'))
    io.require(cat_ref == cohort['source_catalog'] and catalog['source'] == source == pin_demo(source['path'])
               and actor_ref in cohort['actors'] and actor['actor']['pawn_wire'] == wire
               and io.pin(exporter['path']) == exporter, 'Exact original, actor and command reader required')
    clocks = [(row['label'], row['server_tick']) for row in catalog['clock']]
    verify(actor['records'], clocks, actor['source_digest'], actor['samples'])
    states = {tick: (server, value) for tick, server, value in expand(actor['records'], clocks)
              if label-1 <= tick <= label+LAND_FADE_TICKS}
    io.require(list(states) == list(range(label-1, label+LAND_FADE_TICKS+1)) and all(
        state['m_iHealth'] > 0 and state['m_lifeState'] == 0 and state['m_hActiveWeapon'] == edge['weapon']
        and bool(state['m_fFlags'] & 1) == (tick < label) for tick, (_, state) in states.items()),
        'Same living AWP required across the recorded takeoff and blend')
    raw = subprocess.check_output([exporter['path'], source['path'], str(pawn), str(label-1), str(label+1),
                                   '--pawn-handle', str(wire)], timeout=120)
    io.require(len(raw) < 2*1024**2, 'Bounded source command window required')
    commands = json.loads(raw)
    io.require(commands['selected_command_count'] == 3 and not commands['missing_ticks']
               and not commands['duplicate_ticks'] and not commands['unbased_commands_before_or_within_window']
               and not commands['decode_failures_before_or_within_window']
               and commands['identity_proof']['serial'] == wire >> 14, 'Dense same-generation commands required')
    presses = [[row['demo_tick'], row['wrapper']['server_tick_executed'], step['when']]
               for row in commands['commands'] for step in row['usercmd']['base']['subtick_moves']
               if step['button'] == 2 and step['pressed']]
    io.require(presses == edge['presses'] and len(presses) == 1 and presses[0][:2] == [label, states[label][0]],
               'Press must agree with original takeoff and server tick')
    fraction = Fraction(presses[0][2])
    io.require(0 < fraction < 1, 'One fractional jump press required')
    crouch = next((tick for tick, (_, value) in states.items()
                   if tick > label and value['m_flDuckAmount'] is not None and value['m_flDuckAmount'] > 0), None)
    if states[label][1]['m_flDuckAmount'] != 0:
        crouch = None
    return fraction, crouch, [cat_ref, actor_ref]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('recipe-inventory', 'cohort', 'writer', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--takeoff', type=int, required=True)
    parser.add_argument('--rejoin-at-crouch', action='store_true',
                        help='Complete the timing change before a source-verified crouch begins')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    inventory_ref, inventory = document(args.recipe_inventory)
    cohort_ref, cohort = document(args.cohort)
    shape_ref, shape = document(inventory['input']['path'])
    cmd_ref, cmd = io.document(cohort['command_witness']['path'])
    edge, = (row for row in cohort['rows'] if row['label'] == args.takeoff and row['status'] == 'same_label_press')
    parent = pin_demo(inventory['parent']['path'])
    io.require(parent == inventory['parent'] == shape['converted'] and shape_ref == inventory['input']
               and shape['cohort'] == cohort_ref and cmd_ref == cohort['command_witness'],
               'Exact source cohort and converted recipe inventory required')
    fraction, crouch, original_refs = confirm_source(cmd['source'], cmd['exporter'], cohort, edge)
    mp_ref, raw = io.document(DEFAULT_PROFILE)
    io.require(mp_ref == inventory['resource_map'], 'Exact resource index map required')
    mapping, tools = ResourceIndexMap(raw), Toolset()
    context = dict(mapping.context(2), recipe_version=2)
    pawn, first, serial = edge['pawn'], edge['label'], edge['wire'] >> 14
    release = first+LAND_FADE_TICKS
    planned_restore = release-1
    rejoin_elapsed = None
    if args.rejoin_at_crouch:
        io.require(crouch is not None and first+2 <= crouch < first+GROUND_FADE_TICKS,
                   'One separately recorded early crouch onset required')
        planned_restore = crouch
        rejoin_elapsed = crouch-first
    class_id = class_and_packet_index(parent['path'])[0]['CCSPlayerPawn']
    writer = io.pin(args.writer)
    io.require(writer['sha256'] == WRITER_SHA256, 'Exact indexed field writer required')
    args.out.mkdir()
    export = args.out/'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'pose', parent['path'], '--entity', str(pawn),
                    '--from', str(first), '--to', str(release), '--output', str(export)],
                   check=True, capture_output=True, timeout=180)
    with export.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(row['tick']) for row in rows] == list(range(first, release+1)) and all(
        row['life_state'] == '0' and int(row['active_weapon_handle']) == edge['weapon'] and not int(row['flags']) & 1
        for row in rows), 'Exact airborne candidate with the source-held AWP required')
    before, after, edits, schedule, prior = [], [], [], [], {}
    previous_bytes = set()
    for elapsed, row in enumerate(rows[:planned_restore-first+1]):
        tick = int(row['tick'])
        recipe, clips = read_recipe(row, mapping)
        topology, original, _, _ = recipe
        edited, changes = timed_weights(recipe, clips, elapsed, fraction, prior, context, rejoin_elapsed=rejoin_elapsed)
        target = dict(tick=tick, pawn=pawn, serial=serial, slot=int(row['slot']), topology=topology)
        before.append(dict(target, payload=original))
        after.append(dict(target, payload=edited))
        if changes:
            edits.append(dict(tick=tick, fields=changes))
        cells, previous_bytes = phase_byte_writes(original, edited, previous_bytes)
        schedule.extend(dict(tick=tick, entity_index=pawn, class_id=class_id, serial=serial, field_path=[9,33,i],
                             value=dict(type='u32', value=byte)) for i, byte in cells)
    io.require(bool(edits), 'Press fraction must change at least one quantized weight')
    restored = edits[-1]['tick'] + 1
    io.require(restored <= planned_restore and [row['tick'] for row in edits] == list(range(first, restored)),
               'Expected a continuous timing edit followed by an unedited tail before release')
    before = before[:restored-first+1]
    after = after[:restored-first+1]
    ending, end_clips = read_recipe(rows[-1], mapping)
    io.require(jump_layers(ending, end_clips, context) == (None, None)
               and not LANDING_CLIPS.intersection(end_clips.values()), 'Original landing branch must fully exit')
    path, candidate = args.out/'schedule.json', args.out/'candidate.dem'
    path.write_text(json.dumps(dict(writes=schedule), indent=2)+'\n', encoding='utf-8')
    subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes', parent['path'],
                    str(path), str(candidate)], check=True, capture_output=True, timeout=180)
    checks = audit_window(tools, Path(parent['path']), candidate, before, after, class_id, pawn, first, restored,
                          args.out, verify_restoration=True)
    tools.check_unchanged()
    inputs = [inventory_ref, cohort_ref, shape_ref, cmd_ref, cmd['exporter'], *original_refs, mp_ref, writer]
    io.require(all(io.pin(ref['path']) == ref for ref in inputs) and pin_demo(parent['path']) == parent
               and pin_demo(cmd['source']['path']) == cmd['source'], 'Conversion inputs changed')
    report = dict(schema='r22-nested-awp-jump-timing.v1', inputs=inputs, producer=io.pin(__file__),
                  first=first, restored=restored, planned_restore=planned_restore, landing_release=release,
                  pawn=pawn, jump_press=float(fraction),
                  source=cmd['source'], parent=parent, candidate=pin_demo(candidate), schedule=io.pin(path),
                  changes=edits, temporary_pose=io.pin(export), checks=checks, diagnostic_only=True)
    if rejoin_elapsed is not None:
        report['source_crouch_rejoin'] = planned_restore
    result = args.out/'result.json'
    with result.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(result))


if __name__ == '__main__':
    main()
