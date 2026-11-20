"""Carry a verified grounded locomotion restart until a planted-foot recipe takes over."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .audit_locomotion_bank_transitions_v1 import ROLES
from .build_phase_carry_window_v1 import audit_window, shifted
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


PHASE_CYCLE = 65536


def relaxed_offsets(phases, offset):
    """Rejoin the recorded phase with zero slope at both ends of the correction."""
    half_cycle = PHASE_CYCLE // 2
    signed = (offset + half_cycle) % PHASE_CYCLE - half_cycle
    io.require(phases and signed, 'One nonzero cyclic phase correction required')
    # The cubic curve has slope at most 3/2. This horizon caps the
    # instantaneous cadence adjustment at one third, before quantization.
    horizon = max(half_cycle, (9 * abs(signed) + 1) // 2)
    travelled = 0
    offsets = [signed]
    for previous, phase in zip(phases, phases[1:]):
        stride = (phase - previous) % PHASE_CYCLE
        io.require(0 < stride < 2048, 'A single advancing recorded phase is required')
        travelled += stride
        progress = Fraction(min(travelled, horizon), horizon)
        corrected = round(signed * (1 - progress) ** 2 * (1 + 2 * progress))
        io.require((offsets[-1] - corrected) * signed >= 0
                   and abs(corrected - offsets[-1]) <= (stride + 2) // 3,
                   'Rounded phase correction exceeds cadence limit')
        offsets.append(corrected)
    return offsets, horizon


def phase_byte_writes(original, edited, previously_changed):
    """Restore any resident byte that was edited on the preceding publication."""
    changed = {index for index, (before, after) in enumerate(zip(original, edited, strict=True))
               if before != after}
    writes = [(index, edited[index]) for index in sorted(changed | previously_changed) if index < len(edited)]
    return writes, changed


def grounded_prefix(parsed, clips, context):
    topology, payload, _, fields = parsed
    roles = {i: match.groups() for i, name in clips.items() if (match := ROLES.fullmatch(name))}
    indices = tuple(roles)
    io.require(indices in ((0, 1), (0, 1, 3)), 'Expected one supported locomotion prefix')
    tasks = decode(topology, payload, context)['tasks']
    prefix = [(1, []), (1, []), (7, [0, 1])]
    if len(indices) == 3:
        prefix.extend([(1, []), (7, [2, 3])])
    io.require([(task['type_id'], task['dependencies']) for task in tasks[:len(prefix)]] == prefix
               and all(fields[f'task{i}.blend.has_mask']['raw'] == 0 for i in (2, 4) if i < len(prefix)),
               'Expected an unmasked locomotion prefix')
    names = list(roles.values())
    phase_fields = [fields[f'task{i}.sample.normalized_time_raw16'] for i in indices]
    io.require(len({bank for _, bank in names}) == 1 and any(direction != 'idle' for direction, _ in names)
               and all(field['width'] == 16 for field in phase_fields)
               and len({field['raw'] for field in phase_fields}) == 1, 'One marching phase and bank required')
    return phase_fields, names


def build(args):
    first, stop, pawn = args.first, args.stop, args.pawn
    fresh_directory(args.out)
    io.require(3 <= first < stop <= first+128 and 0 < pawn < 16384, 'One bounded grounded window required')
    parent, writer = pin_demo(args.demo), io.pin(args.writer)
    witness_ref, witness = document(args.source_witness)
    resource_ref, resources = io.document(DEFAULT_PROFILE)
    io.require(witness['schema'] == 'locomotion-source-edge-witness.2000948.v1'
               and witness['demo'] == parent and pin_demo(witness['source']['path']) == witness['source']
               and (writer['sha256'], resource_ref['sha256']) == (WRITER_SHA256, MAP_SHA256),
               'Exact paired source and tools required')
    edge, = [r for r in witness['rows'] if (r['pawn'], r['tick']) == (pawn, first)]
    speeds = edge['speed_64hz']
    io.require(edge['version'] == [2, 2] and edge['all_grounded'] and edge['held_stable']
               and not edge['has_source_sequence_change'] and not edge['has_nonzero_source_fixed_cycle']
               and len(speeds) == 6 and min(speeds) > 150 and max(speeds)-min(speeds) < .1,
               'Steady source motion and exact source-held weapon required at the restart')
    before_bank, after_bank = edge['banks']
    weapon, serial = edge['source_active_weapon'], edge['serial']
    mapping, tools = ResourceIndexMap(resources), Toolset()
    context = dict(mapping.context(2), recipe_version=2)
    classes, _ = class_and_packet_index(args.demo)
    class_id = classes['CCSPlayerPawn']
    args.out.mkdir()
    export = args.out/'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'pose', parent['path'], '--entity', str(pawn),
                    '--from', str(first-2), '--to', str(stop), '--output', str(export)],
                   check=True, capture_output=True, timeout=240)
    with export.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(r['tick']) for r in rows] == list(range(first-2, stop+1))
               and all(r['life_state'] == '0' and int(r['active_weapon_handle']) == weapon
                       and int(r['flags']) & 1 for r in rows), 'Exact dense grounded held window required')
    recipes = [read_recipe(row, mapping) for row in rows]
    _, final_clips = recipes[-1]
    io.require(final_clips.get(0, '').startswith('planted_')
               and not any(ROLES.fullmatch(name) for name in final_clips.values()),
               'The terminal planted-foot recipe must retire all phase samplers')
    prefixes = [grounded_prefix(parsed, clips, context) for parsed, clips in recipes[:-1]]
    io.require([name for name, _ in prefixes[1][1]] == [name for name, _ in prefixes[2][1]] == edge['directions']
               and all(all(bank == (before_bank if i < 2 else after_bank) for _, bank in names)
                       for i, (_, names) in enumerate(prefixes)),
               'The same direction roles must cross one bank switch')
    phases = [fields[0]['raw'] for fields, _ in prefixes]
    stride = (phases[1]-phases[0]) % 65536
    io.require(0 < stride < 2048 and abs(phases[2]-stride) <= 2 and
               all(0 < (current-last) % 65536 < 2048 for last, current in zip(phases[2:], phases[3:])),
               'One reset followed by a continuously advancing shared phase required')
    offset = (phases[1]+stride-phases[2]) % PHASE_CYCLE
    offsets = [offset] * (stop-first)
    relaxation = None
    edit_stop = stop
    if args.relax_phase:
        offsets, horizon = relaxed_offsets(phases[2:], offset)
        io.require(offsets[-1] == 0, 'Correction must rejoin the recorded phase before the planted turn')
        edit_stop = first + offsets.index(0)
        relaxation = dict(horizon_phase_counts=horizon, first_recorded_phase_tick=edit_stop,
                          peak_cadence_adjustment_numerator=1, peak_cadence_adjustment_denominator=3)
    originals, targets, writes, changes = [], [], [], []
    previously_changed = set()
    for row, (recipe, _), (fields, names), correction in zip(
            rows[2:-1], recipes[2:-1], prefixes[2:], offsets, strict=True):
        if int(row['tick']) == edit_stop:
            break
        tick = int(row['tick'])
        topology, payload, _, _ = recipe
        edited, cells = shifted(recipe, fields, correction, context)
        identity = dict(tick=tick, pawn=pawn, serial=serial, slot=int(row['slot']), topology=topology)
        originals.append(dict(identity, payload=payload))
        targets.append(dict(identity, payload=edited))
        changes.append(dict(tick=tick, sampler_count=len(names), phase_correction=correction, edits=cells))
        cells, previously_changed = phase_byte_writes(payload, edited, previously_changed)
        writes.extend(dict(tick=tick, entity_index=pawn, class_id=class_id, serial=serial,
                           field_path=[9,33,i], value=dict(type='u32', value=value)) for i, value in cells)
    restoration_index = edit_stop-first+2
    restored_row = rows[restoration_index]
    (topology, payload, _, _), _ = recipes[restoration_index]
    restored = dict(tick=edit_stop, pawn=pawn, serial=serial, slot=int(restored_row['slot']),
                    topology=topology, payload=payload)
    originals.append(restored)
    targets.append(restored)
    restore_cells, _ = phase_byte_writes(payload, payload, previously_changed)
    writes.extend(dict(tick=edit_stop, entity_index=pawn, class_id=class_id, serial=serial,
                       field_path=[9,33,i], value=dict(type='u32', value=value)) for i, value in restore_cells)
    schedule, candidate = args.out/'schedule.json', args.out/'candidate.dem'
    schedule.write_text(json.dumps(dict(writes=writes), indent=2)+'\n', encoding='utf8')
    applied = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                              parent['path'], str(schedule), str(candidate)], capture_output=True, timeout=360)
    (args.out/'writer.log').write_bytes(applied.stdout+applied.stderr)
    applied.check_returncode()
    output_ref = pin_demo(candidate)
    checks = audit_window(tools, args.demo, candidate, originals, targets, class_id, pawn, first, edit_stop,
                          args.out, verify_restoration=True)
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == parent and pin_demo(candidate) == output_ref
               and pin_demo(witness['source']['path']) == witness['source']
               and io.pin(args.source_witness) == witness_ref and io.pin(DEFAULT_PROFILE) == resource_ref
               and io.pin(args.writer) == writer, 'Grounded phase diagnostic inputs changed')
    result = dict(schema='grounded-bank-phase-carry-window.v1', producer=io.pin(__file__),
                  original=witness['source'], parent=parent, candidate=output_ref, source_witness=witness_ref,
                  pawn=pawn, serial=serial, weapon=weapon, first=first, stop=stop, phase_offset=offset,
                  phase_stride=stride, relaxation=relaxation, restored_publication=edit_stop,
                  restoration_writes=len(restore_cells), changed_publications=changes, terminal_clip=final_clips[0],
                  writer=writer, resource_map=resource_ref, schedule=io.pin(schedule), checks=checks,
                  diagnostic_only=True)
    with (args.out/'result.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(args.out/'result.json'), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'source-witness', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    for name in ('pawn', 'first', 'stop'):
        parser.add_argument('--'+name, type=int, required=True)
    parser.add_argument('--relax-phase', action='store_true')
    build(parser.parse_args(argv))


if __name__ == '__main__':
    main()
