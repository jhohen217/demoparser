"""Build two isolated r22 braking probes for native pose comparison."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


PAWN = 152
SERIAL = 101
LABELS = range(457, 460)
SOURCE_SHA256 = 'E37324B8F5786F2D52FA31926D93C562FEB20535B9CDB480EBE5FE6734A3A915'
WRITER_SHA256 = 'C69781FA33B293723D55C7651F77386D0537D28B3E1639C78947F45306B47750'
MAP_SHA256 = 'FD35666B052E52468B6EB2405F1DFB3DF9ABEAF4AF75FD059A91CB9ED289E932'
WEIGHTS = {'plant-muted': (6,), 'lateral-muted': (2, 4)}


def counterfactual(topology, payload, tick, mode, mapping):
    context = dict(mapping.context(2), recipe_version=2)
    recipe = decode(topology, payload, context)
    stream = recipe['payload']
    values = {field['name']: field for field in stream['fields']}
    io.require(encode_fields(recipe['topology']) == topology and encode_fields(stream) == payload,
               'Complete original recipe round trip required')
    tasks = recipe['tasks']
    for index, parents, weight in ((2, [0, 1], 30), (4, [2, 3], 18), (6, [4, 5], 40 * (tick - 456))):
        io.require(tasks[index]['type_id'] == 7 and tasks[index]['dependencies'] == parents
                   and values[f'task{index}.blend.has_mask']['raw'] == 0
                   and values[f'task{index}.blend.weight_raw8']['raw'] == weight,
                   'Expected unmasked locomotion stack and blend weights required')
    for index, name in ((0, 'idle_knife'), (1, 'walk_sw_knife'), (3, 'walk_w_knife'),
                        (5, 'planted_s2n_crossleg_knife')):
        resource = mapping.resource_name(values[f'task{index}.sample.resource_index']['raw'], 2)
        io.require(tasks[index]['type_id'] == 1 and Path(resource).name == name + '.vnmclip_c',
                   'Expected locomotion sampler required')
    changed = []
    mask = 0
    for index in WEIGHTS[mode]:
        field = values[f'task{index}.blend.weight_raw8']
        changed.append(dict(field, after=0))
        mask |= ((1 << field['width']) - 1) << field['offset']
        field['raw'] = 0
    edited = encode_fields(stream)
    delta = int.from_bytes(edited, 'little') ^ int.from_bytes(payload, 'little')
    io.require(len(edited) == len(payload) and delta and not delta & ~mask
               and decode(topology, edited, context)['payload'] == stream,
               'Only declared complete blend fields may change')
    return edited, changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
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
    command = [str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(PAWN),
               '--from', str(LABELS.start), '--to', str(LABELS.stop - 1), '--output', str(export)]
    subprocess.run(command, check=True, capture_output=True, timeout=180)
    with export.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    io.require([int(row['tick']) for row in rows] == list(LABELS)
               and all(row['life_state'] == '0' and row['active_weapon_handle'] == '3736465' for row in rows),
               'Every selected living AK tick required')
    entries = {}
    for mode in WEIGHTS:
        folder = args.out / mode
        folder.mkdir()
        writes, targets, field_changes = [], [], []
        for row in rows:
            tick = int(row['tick'])
            topology = bytes.fromhex(row['topology_hex'])
            payload = bytes(int(row[f'b{i}']) for i in range(int(row['payload_len'])))
            edited, changes = counterfactual(topology, payload, tick, mode, mapping)
            field_changes.append(dict(tick=tick, changes=changes))
            targets.append(dict(tick=tick, pawn=PAWN, serial=SERIAL, slot=int(row['slot']),
                                topology=topology, payload=edited))
            writes.extend(dict(tick=tick, entity_index=PAWN, class_id=pawn_class, serial=SERIAL,
                               field_path=[9, 33, index], value=dict(type='u32', value=value))
                          for index, value in enumerate(edited) if value != payload[index])
        schedule = folder / 'schedule.json'
        schedule.write_text(json.dumps(dict(writes=writes), indent=2) + '\n', encoding='utf8')
        candidate = folder / 'candidate.dem'
        run = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                              source['path'], str(schedule), str(candidate)],
                             capture_output=True, text=True, timeout=180)
        (folder / 'scheduler.log').write_text(run.stdout + run.stderr, encoding='utf8')
        run.check_returncode()
        checks = audit(tools, args.demo, candidate, targets, class_id=pawn_class, target_version=2,
                       scopes=[(PAWN, LABELS.start, LABELS.stop - 1)], last_tick=6570, out=folder)
        entries[mode] = dict(candidate=pin_demo(candidate), schedule=io.pin(schedule),
                             field_changes=field_changes, checks=checks)
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source and io.pin(args.writer) == writer
               and io.pin(DEFAULT_PROFILE) == map_ref, 'Probe input changed')
    report = dict(schema='r22-braking-blend-probes.v1', source=source, writer=writer,
                  resource_map=map_ref, producer=io.pin(__file__), toolset=tools.receipt(), probes=entries,
                  pawn=PAWN, serial=SERIAL, labels=list(LABELS), temporary_pose=io.pin(export),
                  scope='Counterfactuals only. Native blend effects and source-pose accuracy are separate.')
    path = args.out / 'result.json'
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf8')
    print(json.dumps(dict(report=io.pin(path), probes=list(entries))))


if __name__ == '__main__':
    main()
