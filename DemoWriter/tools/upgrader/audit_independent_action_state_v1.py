"""Compare source and restored pawn state around independent-match weapon events."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import tempfile

import cramjam

from .audit_external_player_state_v1 import class_id
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, read_demo
from .external_cs2_upgrader_v1 import event_rows, wire
from .extract_legacy_action_intents_v1 import event_projection
from .extract_original_body_inputs_v1 import chain


PAWN = 'CCSPlayerPawn'
ROOT = ('m_angEyeAngles', 'm_iHealth', 'm_lifeState', 'm_fFlags', 'm_hGroundEntity', 'm_MoveType')
BODY = ('m_angRotation', *('m_'+s+a for s in ('cell', 'vec') for a in 'XYZ'))
FIELDS = {name: (name,) for name in ROOT}
FIELDS.update({name: ('CBodyComponent', name) for name in BODY})
FIELDS.update(m_hActiveWeapon=('m_pWeaponServices', 'm_hActiveWeapon'),
              m_flDuckAmount=('m_pMovementServices', 'm_flDuckAmount'))
RECIPES = {name: ('CBodyComponent', name) for name in
           ('m_nSerializePoseRecipeVersionAG2', 'm_nSerializePoseRecipeAG2ActiveSlot',
            'm_SerializePoseRecipeAG2Dynamic')}
ABSENT = '<absent/default>'


def schema_and_packets(demo, restored):
    data = read_demo(demo['path'])
    io.require(pin_demo(demo['path']) == demo, 'Demo changed during read')
    serializers, schema = schema_from_demo(data, cramjam.snappy.decompress_raw)
    selectors = FIELDS | RECIPES if restored else FIELDS
    fields = {name: chain(serializers, PAWN, path) for name, path in selectors.items()}
    packet_frames = {}
    for ordinal, frame in enumerate(wire.frames(data)):
        if frame[1] & ~64 == 7:
            packet_frames[frame[2]] = ordinal
    return class_id(data, PAWN), schema, fields, packet_frames


def pick_actions(events, common_labels):
    """Choose the first, middle and last eligible event for each exact weapon name."""
    by_weapon = defaultdict(list)
    excluded = Counter()
    for event in events:
        if event['name'] != 'weapon_fire':
            continue
        weapon = event['keys']['weapon']
        handle = event['keys'].get('userid_pawn')
        if type(handle) is not int or handle in (-1, 0, 0xffffffff):
            excluded['missing_pawn_handle'] += 1
            continue
        projection = event_projection(handle)
        if projection['retained_bit14']:
            excluded['index_outside_network_domain'] += 1
            continue
        tick = event['tick']
        if not {tick-1, tick, tick+1} <= common_labels:
            excluded['missing_adjacent_packet'] += 1
            continue
        by_weapon[weapon].append(dict(tick=tick, pawn=projection['index15'],
                                      serial=projection['serial_low10'], weapon=weapon))
    actions = []
    for samples in by_weapon.values():
        actions.extend(samples[i] for i in sorted({0, len(samples)//2, len(samples)-1}))
    return sorted(actions, key=lambda row: (row['tick'], row['pawn'], row['serial'])), dict(excluded)


def read_cells(reader, demo, class_number, fields, packets, cells, out):
    paths = {tuple(item['path']): name for name, item in fields.items()}
    io.require(len(paths) == len(fields), 'Each field needs a unique path')
    query = [dict(tick=tick, entity_id=pawn, serial=serial, class_id=class_number,
                  field_paths=list(paths)) for tick, pawn, serial in sorted(cells)]
    with out.open('x', encoding='utf8') as file:
        json.dump(dict(queries=query), file, separators=(',', ':'))
    run = subprocess.run([reader['path'], demo['path'], str(out)], capture_output=True, timeout=360)
    io.require(run.returncode == 0, 'Source packet reader failed: '+run.stderr.decode('utf8', 'replace')[-2000:])
    io.require(len(run.stdout) < 16*1024**2, 'Bounded field output required')
    rows = defaultdict(dict)
    for row in json.loads(run.stdout):
        key = (row['tick'], row['entity_id'], row['serial'])
        io.require(key in cells and row['class_id'] == class_number, 'Unexpected field readback identity')
        if row['source_frame_command'] != 7:
            continue
        if row['source_frame_ordinal'] != packets[key[0]]:
            continue
        name = paths[tuple(row['field_path'])]
        io.require(name not in rows[key] and row['schema_type'] == fields[name]['schema_type'],
                   'Duplicate or mismatched field')
        rows[key][name] = row['value']
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('preflight', 'reader', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    io.require(not args.out.exists(), 'Fresh action-state report required')
    fixture, spec = io.document(args.preflight)
    io.require(spec['schema'] == 'independent-nuke-archived-input-preflight.2000947.v1'
               and (spec['source_protocol'], spec['source_header'], spec['map']) == (14055, 10231, 'de_nuke'),
               'Exact independent legacy Nuke inputs required')
    reader = io.pin(args.reader)
    old, new = spec['source'], spec['historical_candidate']
    old_class, old_schema, old_fields, old_packets = schema_and_packets(old, False)
    new_class, new_schema, new_fields, new_packets = schema_and_packets(new, True)
    events = event_rows(Path(old['path']))
    io.require(event_rows(Path(new['path'])) == events, 'Candidate game events changed')
    actions, excluded = pick_actions(events, old_packets.keys() & new_packets.keys())
    io.require(bool(actions), 'Recorded action anchors required')
    cells = {(row['tick']+delta,row['pawn'],row['serial']) for row in actions for delta in (-1,0,1)}
    with tempfile.TemporaryDirectory(dir=io.SCRATCH, prefix='independent-action-query-') as tmp:
        source = read_cells(reader, old, old_class, old_fields, old_packets, cells, Path(tmp)/'source.json')
        candidate = read_cells(reader, new, new_class, new_fields, new_packets, cells, Path(tmp)/'candidate.json')
    mismatch = Counter()
    unknown = Counter()
    recipe_versions = Counter()
    details = []
    comparable = 0
    for tick, pawn, serial in sorted(cells):
        key = (tick, pawn, serial)
        left, right = source[key], candidate[key]
        differences = []
        unset = []
        for field in FIELDS:
            a, b = left.get(field, ABSENT), right.get(field, ABSENT)
            if ABSENT in (a, b):
                unknown[field] += 1
                unset.append(field)
            else:
                comparable += 1
                if a != b:
                    mismatch[field] += 1
                    differences.append(dict(field=field, source=a, candidate=b))
        recipe = {field: right.get(field, ABSENT) for field in RECIPES}
        recipe_versions[recipe['m_nSerializePoseRecipeVersionAG2']] += 1
        details.append(dict(tick=tick, pawn=pawn, serial=serial,
                            source_ordinary_frame=old_packets[tick], candidate_ordinary_frame=new_packets[tick],
                            unknown=unset, differences=differences, recipe=recipe))
    io.require(io.pin(args.preflight) == fixture and io.pin(args.reader) == reader
               and pin_demo(old['path']) == old and pin_demo(new['path']) == new, 'Audit input changed')
    out = dict(schema='independent-nuke-action-state-audit.2000947.v1', producer=io.pin(__file__),
               preflight=fixture, reader=reader, source=old, candidate=new,
               source_schema=old_schema, candidate_schema=new_schema, fields=list(FIELDS),
               weapon_names=sorted({a['weapon'] for a in actions}), anchors=actions,
               event_skips=excluded, events_preserved=len(events), action_rows=details,
               distinct_action_cells=len(cells), comparable_fields=comparable,
               known_field_mismatches=dict(mismatch), unknown_fields=dict(unknown),
               candidate_recipe_versions=dict(recipe_versions),
               pawn_identity_scope='Event index15 and serial-low10 projected, then matched by exact packet readback.',
               native_seam_or_attachment_qualified=False, source_body_reconstruction_altered=False,
               conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='\n') as file:
        json.dump(out, file, indent=2)
        file.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), anchors=len(actions), cells=len(cells),
                          comparable_fields=comparable, mismatches=dict(mismatch),
                          unknown=dict(unknown), recipe_versions=dict(recipe_versions))))


if __name__ == '__main__':
    main()
