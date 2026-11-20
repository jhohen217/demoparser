"""Isolate the locomotion bank and phase reset during the r22 Tec-9 draw."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .build_r22_braking_probes_v1 import MAP_SHA256, SOURCE_SHA256, WRITER_SHA256
from .build_r22_run_to_idle_probe_v1 import SAMPLE_TASKS, read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


PAWN = 143
SERIAL = 847
WEAPON = 1541042
FIRST = 3467
LAST = 3468
MODES = ('phase', 'bank', 'both')
BANK = dict(knife=('idle_knife', 'walk_sw_knife', 'walk_w_knife'),
            pistol=('idle_pistol', 'walk_sw_pistol', 'walk_w_pistol'))


def edit_recipe(parsed, prior, phase_offset, mode, mapping):
    topology, payload, stream, fields = parsed
    changes = []
    mask = 0
    for index in SAMPLE_TASKS:
        prefix = f'task{index}.sample.'
        edits = {}
        if mode in ('bank', 'both'):
            key = prefix + 'resource_index'
            edits[key] = prior[key]['raw']
        if mode in ('phase', 'both'):
            key = prefix + 'normalized_time_raw16'
            edits[key] = fields[key]['raw'] + phase_offset
        for key, replacement in edits.items():
            field = fields[key]
            io.require(0 <= replacement < 1 << field['width'] and replacement != field['raw'],
                       'Expected nonwrapping diagnostic value')
            changes.append(dict(field, after=replacement))
            mask |= ((1 << field['width']) - 1) << field['offset']
            field['raw'] = replacement
    edited = encode_fields(stream)
    delta = int.from_bytes(payload, 'little') ^ int.from_bytes(edited, 'little')
    context = dict(mapping.context(2), recipe_version=2)
    io.require(len(edited) == len(payload) and delta and not (delta & ~mask)
               and decode(topology, edited, context)['payload'] == stream,
               'Only declared sample fields may change')
    return edited, changes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--mode', choices=MODES, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source = pin_demo(args.demo)
    writer = io.pin(args.writer)
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    io.require((source['sha256'], writer['sha256'], map_ref['sha256']) ==
               (SOURCE_SHA256, WRITER_SHA256, MAP_SHA256), 'Exact r22 probe inputs required')
    mapping = ResourceIndexMap(map_doc)
    tools = Toolset()
    pawn_class = class_id(args.demo.read_bytes(), 'CCSPlayerPawn')
    args.out.mkdir()
    export = args.out / 'temporary-pose.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(PAWN),
                    '--from', str(FIRST - 2), '--to', str(LAST), '--output', str(export)],
                   check=True, capture_output=True, timeout=180)
    with export.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(row['tick']) for row in rows] == list(range(FIRST - 2, LAST + 1))
               and all(row['life_state'] == '0' and int(row['active_weapon_handle']) == WEAPON
                       and row['slot'] == '3' for row in rows),
               'Consecutive living Tec-9 rows and exact recipe slot required')
    specifications = (
        (('walk_w_knife', 'run_sw_knife', 'run_w_knife'), 19097, (0, 40)),
        (BANK['knife'], 20121, (2, 219)),
        (BANK['pistol'], 1024, (1, 163)),
        (BANK['pistol'], 2048, (0, 111)),
    )
    recipes = []
    for row, (clips, phase, weights) in zip(rows, specifications, strict=True):
        clock = int(row['tick']) + 136667
        recipes.append(read_recipe(row, mapping, clips, phase, weights, clock))
    io.require(len({recipe[0] for recipe in recipes}) == 1, 'Same base topology required')
    stride_before = specifications[1][1] - specifications[0][1]
    stride_after = specifications[3][1] - specifications[2][1]
    io.require(stride_before == stride_after == 1024, 'Matching observed phase strides required')
    offset = specifications[1][1] + stride_before - specifications[2][1]
    writes, targets, changes = [], [], []
    for tick, recipe in zip(range(FIRST, LAST + 1), recipes[2:], strict=True):
        topology, original, _, _ = recipe
        edited, fields = edit_recipe(recipe, recipes[1][3], offset, args.mode, mapping)
        changes.append(dict(tick=tick, field_changes=fields))
        targets.append(dict(tick=tick, pawn=PAWN, serial=SERIAL, slot=3, topology=topology, payload=edited))
        writes.extend(dict(tick=tick, entity_index=PAWN, class_id=pawn_class, serial=SERIAL,
                           field_path=[9, 33, i], value=dict(type='u32', value=value))
                      for i, value in enumerate(edited) if value != original[i])
    schedule = args.out / 'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes), indent=2) + '\n', encoding='utf8')
    candidate = args.out / 'candidate.dem'
    result = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                             source['path'], str(schedule), str(candidate)],
                            capture_output=True, text=True, timeout=180)
    (args.out / 'scheduler.log').write_text(result.stdout + result.stderr, encoding='utf8')
    result.check_returncode()
    checks = audit(tools, args.demo, candidate, targets, class_id=pawn_class, target_version=2,
                   scopes=[(PAWN, FIRST, LAST)], last_tick=6570, out=args.out)
    io.require(checks['changed_packet_kinds'] == {7: len(targets)}, 'One delta per selected publication required')
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source and io.pin(args.writer) == writer
               and io.pin(DEFAULT_PROFILE) == map_ref, 'Probe input changed')
    report = dict(schema='r22-tec9-phase-bank-probe.v1', producer=io.pin(__file__), source=source,
                  candidate=pin_demo(candidate), mode=args.mode, pawn=PAWN, serial=SERIAL, weapon_wire=WEAPON,
                  phase_stride=stride_before, carried_phase_offset=offset,
                  changes=changes, restored_at=LAST + 1, schedule=io.pin(schedule), checks=checks,
                  writer=writer, resource_map=map_ref, toolset=tools.receipt(),
                  temporary_pose=io.pin(export), diagnostic_only=True)
    path = args.out / 'result.json'
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf8')
    print(json.dumps(dict(report=io.pin(path), mode=args.mode, candidate=report['candidate'])))


if __name__ == '__main__':
    main()
