"""Hold the preceding run blend at every transition in the audited r22 cohort."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .build_r22_braking_probes_v1 import MAP_SHA256, SOURCE_SHA256, WRITER_SHA256
from .build_r22_run_to_idle_probe_v1 import BLEND_TASKS, SAMPLE_TASKS, read_recipe
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


CENSUS_SHA256 = '3E97775780FFD0323A653776EB782580FA491EAA18AA4FA85A9E50C8BB69C17B'
CHANGED_FIELDS = (
    *(f'task{i}.sample.resource_index' for i in SAMPLE_TASKS),
    *(f'task{i}.blend.weight_raw8' for i in BLEND_TASKS),
)


def verified_recipe(row, tick, witness, mapping):
    io.require(int(row['tick']) == tick and row['life_state'] == '0'
               and len(witness['phase']) == len(SAMPLE_TASKS) and len(set(witness['phase'])) == 1,
               'Exact living publication and shared locomotion phase required')
    topology, payload, stream, fields = read_recipe(
        row, mapping, witness['clips'], witness['phase'][0], witness['weights'], witness['header'])
    io.require(topology.hex() == witness['topology'], 'Transition topology differs from census')
    return topology, payload, stream, fields


def hold(previous, current, transition, mapping):
    tick = transition['label']
    io.require(transition['previous']['label'] == tick - 1, 'Adjacent census publications required')
    prior_topology, _, _, prior_fields = verified_recipe(previous, tick - 1, transition['previous'], mapping)
    topology, payload, stream, fields = verified_recipe(current, tick, transition['current'], mapping)
    io.require(prior_topology == topology and previous['slot'] == current['slot']
               and previous['active_weapon_handle'] == current['active_weapon_handle'],
               'Same topology, slot and active weapon required')
    changes = []
    mask = 0
    for name in CHANGED_FIELDS:
        field = fields[name]
        replacement = prior_fields[name]['raw']
        if replacement == field['raw']:
            continue
        changes.append(dict(field, after=replacement))
        mask |= ((1 << field['width']) - 1) << field['offset']
        field['raw'] = replacement
    edited = encode_fields(stream)
    delta = int.from_bytes(edited, 'little') ^ int.from_bytes(payload, 'little')
    context = dict(mapping.context(2), recipe_version=2)
    io.require(len(edited) == len(payload) and delta and not (delta & ~mask)
               and decode(topology, edited, context)['payload'] == stream,
               'Only specified locomotion fields may change')
    return topology, payload, edited, changes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'census', 'writer', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source = pin_demo(args.demo)
    census_ref, census = io.document(args.census)
    writer = io.pin(args.writer)
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    io.require((source['sha256'], census_ref['sha256'], writer['sha256'], map_ref['sha256']) ==
               (SOURCE_SHA256, CENSUS_SHA256, WRITER_SHA256, MAP_SHA256), 'Exact r22 cohort inputs required')
    io.require(census['resources'] == map_ref and len(census['transitions']) == 10,
               'Complete verified transition census required')
    mapping = ResourceIndexMap(map_doc)
    tools = Toolset()
    pawn_class = class_id(args.demo.read_bytes(), 'CCSPlayerPawn')
    by_pawn = defaultdict(list)
    for entry in census['transitions']:
        by_pawn[entry['pawn']].append(entry)
    args.out.mkdir()
    exports, writes, targets, edits = [], [], [], []
    for pawn, entries in sorted(by_pawn.items()):
        labels = {label for entry in entries for label in (entry['label'] - 1, entry['label'])}
        export = args.out / f'temporary-pawn-{pawn}.csv'
        subprocess.run([str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(pawn),
                        '--from', str(min(labels)), '--to', str(max(labels)), '--output', str(export)],
                       check=True, capture_output=True, timeout=180)
        exports.append(io.pin(export))
        with export.open(newline='', encoding='utf8') as stream:
            rows = {int(row['tick']): row for row in csv.DictReader(stream) if int(row['tick']) in labels}
        io.require(rows.keys() == labels, 'Each selected transition needs both publications')
        for entry in sorted(entries, key=lambda item: item['label']):
            tick = entry['label']
            serial, index = divmod(entry['pawn_wire'], 1 << 14)
            io.require(index == pawn, 'Exact source pawn generation required')
            topology, original, edited, changes = hold(rows[tick - 1], rows[tick], entry, mapping)
            targets.append(dict(tick=tick, pawn=pawn, serial=serial, slot=int(rows[tick]['slot']),
                                topology=topology, payload=edited))
            edits.append(dict(pawn=pawn, serial=serial, tick=tick, changes=changes))
            writes.extend(dict(tick=tick, entity_index=pawn, class_id=pawn_class, serial=serial,
                               field_path=[9, 33, offset], value=dict(type='u32', value=value))
                          for offset, value in enumerate(edited) if value != original[offset])
    schedule = args.out / 'schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes), indent=2) + '\n', encoding='utf8')
    candidate = args.out / 'candidate.dem'
    result = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                             source['path'], str(schedule), str(candidate)],
                            capture_output=True, text=True, timeout=180)
    (args.out / 'scheduler.log').write_text(result.stdout + result.stderr, encoding='utf8')
    result.check_returncode()
    checks = audit(tools, args.demo, candidate, targets, class_id=pawn_class, target_version=2,
                   scopes=[(row['pawn'], row['tick'], row['tick']) for row in targets], last_tick=6570, out=args.out)
    io.require(checks['changed_packet_kinds'] == {7: len(targets)}, 'Expected one delta per transition')
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source and io.pin(args.census) == census_ref
               and io.pin(args.writer) == writer and io.pin(DEFAULT_PROFILE) == map_ref, 'Probe input changed')
    report = dict(schema='r22-run-blend-cohort.v1', producer=io.pin(__file__), source=source,
                  census=census_ref, writer=writer, resources=map_ref, toolset=tools.receipt(),
                  candidate=pin_demo(candidate), edits=edits, schedule=io.pin(schedule), checks=checks,
                  temporary_pose_exports=exports, diagnostic_only=True)
    path = args.out / 'result.json'
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf8')
    print(json.dumps(dict(report=io.pin(path), candidate=report['candidate'], publications=len(targets))))


if __name__ == '__main__':
    main()
