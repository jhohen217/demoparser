"""Build a same-version r22 comparison with only the AK Aim subtype changed."""
import argparse
import csv
from itertools import zip_longest
import json
from pathlib import Path
import subprocess

from .aim_weapon_context_2000947_v1 import AimWeaponContexts
from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import path_map
from .numeric_report_io_v1 import document
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import ResourceIndexMap


PAWN = 152
FIRST = 409
LAST = 490
LABELS = (408, 409, 427, 428, 450, 466, 479, 491)


def export_pose(tools, demo, out, first, last):
    command = [str(tools.tool('demo-writer')), 'pose', str(demo), '--entity', str(PAWN),
               '--from', str(first), '--to', str(last), '--output', str(out)]
    subprocess.run(command, capture_output=True, check=True, timeout=120)


def recipes(tools, demo, out):
    export_pose(tools, demo, out, FIRST - 1, LAST + 1)
    rows = {}
    with out.open(newline='') as stream:
        for row in csv.DictReader(stream):
            tick = int(row['tick'])
            io.require(row['life_state'] == '0' and tick not in rows, 'Unique living pose labels required')
            size = int(row['payload_len'])
            rows[tick] = dict(tick=tick, slot=int(row['slot']), topology=bytes.fromhex(row['topology_hex']),
                              payload=bytes(int(row[f'b{i}']) for i in range(size)))
    io.require(list(rows) == list(range(FIRST - 1, LAST + 2)), 'Complete pose and boundary coverage required')
    return rows


def weapon_binding(demo, reader, discovery, out, pawn_wire, handle, scope):
    data = demo.read_bytes()
    pawn_class = class_id(data, 'CCSPlayerPawn')
    weapon_class = class_id(data, 'CAK47')
    weapon_id = handle & 0x3fff
    weapon_serial = handle >> 14
    anchor = [dict(tick=scope[0], entity_id=entity, class_id=cid, serial=serial, field_paths=[])
              for entity, cid, serial in ((PAWN, pawn_class, pawn_wire >> 14),
                                          (weapon_id, weapon_class, weapon_serial))]
    with discovery.open('x', encoding='utf8') as stream:
        json.dump(dict(queries=anchor), stream)
    raw = subprocess.check_output([reader['path'], str(demo), str(discovery)], timeout=180)
    io.require(len(raw) < 8*1024**2, 'Bounded schema discovery required')
    discovered = json.loads(raw)
    owner_path = path_map([row for row in discovered if row['entity_id'] == PAWN],
                          ('m_hActiveWeapon',))['m_hActiveWeapon']
    weapon_paths = path_map([row for row in discovered if row['entity_id'] == weapon_id],
                            ('m_iItemDefinitionIndex', 'm_nSubclassID', 'm_hOwnerEntity'))
    fields = {}
    for tick in scope:
        fields[tick, PAWN, tuple(owner_path)] = f'U32({handle})'
        fields[tick, weapon_id, tuple(weapon_paths['m_iItemDefinitionIndex'])] = 'U32(7)'
        fields[tick, weapon_id, tuple(weapon_paths['m_hOwnerEntity'])] = f'U32({pawn_wire})'
    queries = []
    for tick in scope:
        queries.extend([
            dict(tick=tick, entity_id=PAWN, class_id=pawn_class, serial=pawn_wire >> 14, field_paths=[owner_path]),
            dict(tick=tick, entity_id=weapon_id, class_id=weapon_class, serial=weapon_serial,
                 field_paths=list(weapon_paths.values())),
        ])
    with out.open('x', encoding='utf8') as stream:
        json.dump(dict(queries=queries), stream)
    raw = subprocess.check_output([reader['path'], str(demo), str(out)], timeout=180)
    observed = {}
    chains = {}
    for row in json.loads(raw):
        entity = row['entity_id']
        weapon_row = entity == weapon_id
        io.require(entity in (PAWN, weapon_id) and row['class_id'] == (weapon_class if weapon_row else pawn_class)
                   and row['serial'] == (weapon_serial if weapon_row else pawn_wire >> 14),
                   'Held item class or lifetime changed')
        key = (row['tick'], entity, tuple(row['field_path']))
        io.require(key not in observed and row['source_frame_command'] == 7, 'Unique ordinary packet required')
        observed[key] = row['value']
        if weapon_row and row['field_path'] == weapon_paths['m_nSubclassID']:
            chains[row['tick']] = row['value']
    io.require(len(observed) == len(queries)*2 and all(observed[key] == value for key, value in fields.items())
               and set(chains) == set(scope) and len(set(chains.values())) == 1,
               'Exact active AK item, owner and stable subclass required')
    return dict(pawn_class=pawn_class, weapon_class=weapon_class, weapon_handle=handle,
                item_definition=7, weapon_subclass=next(iter(chains.values())), evidence_rows=len(observed))


def patch_subtype(row, context, category, subtype):
    decoded = decode(row['topology'], row['payload'], context)
    aim, = [task for task in decoded['tasks'] if task['type_id'] == 14]
    prefix = f"task{aim['index']}.aim."
    stream = decoded['payload']
    fields = {field['name']: field for field in stream['fields']}
    selected = fields[prefix + 'member98.raw5']
    io.require(fields[prefix + 'member97.raw3']['raw'] == category and selected['raw'] == 0,
               'Explicit previous category and zero subtype required')
    selected['raw'] = subtype
    output = encode_fields(stream)
    before = int.from_bytes(row['payload'], 'little')
    after = int.from_bytes(output, 'little')
    io.require(before ^ after == subtype << selected['offset'], 'Only the five-bit subtype may change')
    return output, fields['header']['raw'], fields[prefix + 'member80.raw8']['raw']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('role-audit', 'writer', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--writer-sha256', required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    role_ref, role = document(args.role_audit)
    source_ref = role['demo']
    source = Path(source_ref['path'])
    orig_ref, original = document(Path(role['original']['path']))
    rebuild_ref, rebuild = document(Path(role['rebuild']['path']))
    io.require(orig_ref == role['original'] and rebuild_ref == role['rebuild']
               and role['all_living_recipes_byte_exact'] and pin_demo(source) == source_ref,
               'Audited continuous recipe and source inputs required')
    reader = original['packet_reader']
    writer = io.pin(args.writer)
    io.require(io.pin(reader['path']) == reader and writer['sha256'] == args.writer_sha256.upper(),
               'Pinned typed reader and schedule writer required')
    actor, = [entry for entry in original['actors'] if entry['actor']['pawn'] == PAWN]
    ref, catalog = document(Path(actor['catalog']['path']))
    io.require(ref == actor['catalog'] and catalog['actor'] == actor['actor'], 'Exact source pawn generation required')
    pawn_wire = actor['actor']['pawn_wire']
    clocks = [(entry['label'], entry['server_tick']) for entry in original['clock']]
    clock = dict(clocks)
    scope = list(range(FIRST, LAST + 1))
    verify(catalog['records'], clocks, catalog['source_digest'], catalog['samples'])
    handles = {row['m_hActiveWeapon'] for label, _, row in expand(catalog['records'], clocks) if label in scope}
    handle, = handles
    context = rebuild['context']
    mapping = ResourceIndexMap.current()
    io.require(context == dict(mapping.context(2), recipe_version=2), 'Exact unchanged low2 context required')
    contexts = AimWeaponContexts.current()
    ak = contexts.get('weapon_ak47', previous=contexts.cold_context())
    io.require(ak == contexts.get('weapon_ak47', previous=dict(category=7, type=31)) and ak['type'] != 0,
               'Unconditional assigned AK subtype required')
    tools = Toolset()
    args.out.mkdir()
    discovery = args.out/'temporary-discovery.json'
    weapon_query = args.out/'temporary-weapon-query.json'
    identity = weapon_binding(source, reader, discovery, weapon_query, pawn_wire, handle, scope)
    before_path = args.out/'temporary-base.csv'
    after_path = args.out/'temporary-probe.csv'
    rows = recipes(tools, source, before_path)
    expected = {}
    writes = []
    comparisons = []
    dirty_indices = set()
    for tick, base in rows.items():
        if tick < FIRST:
            continue
        if tick <= LAST:
            payload, header, hand = patch_subtype(base, context, ak['category'], ak['type'])
            io.require(header == clock[tick], 'Recipe must match source server clock')
            comparisons.append(dict(tick=tick, header=header, hand=hand, unchanged_subtype=0, probe_subtype=ak['type']))
        else:
            payload = base['payload']
        expected[tick] = dict(base, pawn=PAWN, serial=pawn_wire >> 14, payload=payload)
        changed = {index for index, (value, old) in enumerate(zip(payload, base['payload'], strict=True))
                   if value != old}
        # Dynamic vectors send sparse deltas. Restore an old modified byte
        # when the field moves to a different offset or the window ends.
        for index in sorted(changed | {i for i in dirty_indices if i < len(payload)}):
            writes.append(dict(tick=tick, entity_index=PAWN, class_id=identity['pawn_class'], serial=pawn_wire >> 14,
                               field_path=[9, 33, index], value=dict(type='u32', value=payload[index])))
        # Shrink removes out-of-range elements. A later expansion is verified
        # over the complete remaining pose history below.
        dirty_indices = changed
    io.require(not dirty_indices, 'Every modified resident byte must be restored at the boundary')
    schedule = args.out/'schedule.json'
    with schedule.open('x', encoding='utf8') as stream:
        json.dump(dict(writes=writes), stream)
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'], '--replace-existing-delta-writes', str(source),
                          str(schedule), str(candidate)], capture_output=True, timeout=180)
    (args.out/'scheduler.log').write_bytes(run.stdout + run.stderr)
    run.check_returncode()
    observed = recipes(tools, candidate, after_path)
    for tick, before in rows.items():
        want = expected[tick]['payload'] if tick in expected else before['payload']
        io.require(observed[tick] == dict(before, payload=want), f'Exact pose, slot and boundary readback required at {tick}')
    post_base = args.out/'temporary-post-base.csv'
    post_probe = args.out/'temporary-post-probe.csv'
    export_pose(tools, source, post_base, LAST + 1, clocks[-1][0])
    export_pose(tools, candidate, post_probe, LAST + 1, clocks[-1][0])
    post_base_ref, post_probe_ref = io.pin(post_base), io.pin(post_probe)
    post_count = 0
    with post_base.open(newline='') as left, post_probe.open(newline='') as right:
        for old, new in zip_longest(csv.DictReader(left), csv.DictReader(right)):
            io.require(old is not None and new is not None and old['tick'] == new['tick'],
                       'Complete matching post-window labels required')
            if int(old['tick']) == LAST + 1:
                # The restoration is an actual packet write even though the
                # resident pose data agrees at this label.
                old.pop('writes')
                new.pop('writes')
            io.require(old == new, f"Post-window pose differs at {old['tick']}")
            post_count += 1
    io.require(post_count > 0, 'Post-window coverage required')
    checks = audit(tools, source, candidate, list(expected.values()), class_id=identity['pawn_class'],
                   target_version=2, scopes=[(PAWN, FIRST, LAST + 1)], last_tick=clocks[-1][0], out=args.out)
    tools.check_unchanged()
    contexts.check_unchanged()
    sources = (role_ref, orig_ref, rebuild_ref, ref, reader, writer, mapping.reference)
    io.require(pin_demo(source) == source_ref and all(io.pin(item['path']) == item for item in sources),
               'Probe inputs changed')
    samples = {str(tick): dict(base=rows[tick]['payload'].hex(), probe=observed[tick]['payload'].hex(),
                               topology=rows[tick]['topology'].hex(), header=clock[tick]) for tick in LABELS}
    report = dict(schema='r22-aim-subtype-only-probe.v1', producer=io.pin(__file__), source=source_ref,
                  candidate=pin_demo(candidate), role_audit=role_ref, dependencies=sources,
                  actor=actor['actor'], weapon=identity, context=context, classifier=contexts.receipt(),
                  modified_labels=[FIRST, LAST], comparison_labels=LABELS, subtype=ak['type'],
                  changed_rows=comparisons, scheduled_payload_bytes=len(writes), samples=samples, checks=checks,
                  post_window_matching_pose_rows=post_count,
                  temporary_files=[io.pin(path) for path in (before_path, after_path, discovery, weapon_query, schedule)]
                                  + [checks['temporary_query'], post_base_ref, post_probe_ref],
                  native_qualified=False, conversion_qualified=False, promoted=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), candidate=report['candidate'], rows=len(comparisons), writes=len(writes))))


if __name__ == '__main__':
    main()
