"""Build matched high1 cache probes for several source weapon transitions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from .aim_payload_builder_2000943_v1 import build
from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .build_continuous_aim_cache_probe_v1 import reads_cached_pose, restored_poses
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .project_continuous_body_aim_v1 import Projection, io, pinned_document
from .source_state_deltas_v1 import expand, verify


SEED, ALTERNATE = 7, 8


def change_cache_id(topology, payload, context):
    decoded = decode(topology, payload, context)
    field, = [f for f in decoded['payload']['fields'] if f['name'].endswith('.aim.member70.raw6')]
    io.require(field['raw'] == SEED and field['width'] == 6, 'Expected seeded six-bit cache field')
    field['raw'] = ALTERNATE
    changed = encode_fields(decoded['payload'])
    io.require(len(payload) == len(changed) and
               int.from_bytes(payload, 'little') ^ int.from_bytes(changed, 'little')
               == (SEED ^ ALTERNATE) << field['offset'], 'Cache control changed complementary bits')
    return changed


def project_case(p, original, spec, directory):
    pawn, first_read, weapon, item_definition = spec
    base_csv = directory/f'base-pose-{pawn}.csv'
    rows = p.actor_rows(pawn, base_csv)
    source_actor, = [row for row in original['actors'] if row['actor']['pawn'] == pawn]
    document = pinned_document(source_actor['catalog'])
    p.dependencies.append(source_actor['catalog'])
    io.require(document['actor'] == p.actors[pawn]['actor'] == source_actor['actor'],
               'Original and rebuilt pawn lifetimes differ')
    clocks = list(p.clock.items())
    verify(document['records'], clocks, document['source_digest'], len(clocks))
    first, endpoint, restore = first_read-3, first_read+4, first_read+6
    labels = range(first-1, restore+1)
    source = {label: (tick, state) for label, tick, state in expand(document['records'], clocks) if label in labels}
    io.require(not set(labels).intersection(original['checkpoints']) and all(t in rows and t in source for t in labels),
               'Complete history outside source checkpoints required')
    held = rows[first_read]['handle']
    io.require(rows[first_read-1]['handle'] != held
               and all(not reads_cached_pose(rows[t]) for t in range(first, first_read))
               and all(reads_cached_pose(rows[t]) and rows[t]['handle'] == held and rows[t]['weapon'] == weapon
                       for t in range(first_read, restore)), 'Expected switch with valid cache history and blend')
    context = dict(p.context, recipe_version=65538)
    witnesses = {}
    changes = Counter()
    for label in labels:
        row = rows[label]
        header, state = source[label]
        io.require(state['m_lifeState'] == 0 and state['m_iHealth'] > 0
                   and state['m_hActiveWeapon'] == row['handle'] and header == row['header'],
                   f'Original held handle or publication differs at {pawn}:{label}')
        payload = row['payload']
        high1 = first <= label < restore
        if high1:
            fields = dict(row['fields'], **{'member70.raw6': SEED})
            result = build(row['topology'], payload, p.context, fields)
            io.require(result['context'] == context and result['opaque_suffix_preserved']
                       and result['non_target_fields_preserved'], 'Exact high1 extension required')
            payload = result['payload']
            changes.update(key for key, old in row['original_common'].items() if fields[key] != old)
        alternate = change_cache_id(row['topology'], payload, context) if label == endpoint else payload
        witnesses[label] = dict(header=header, slot=row['slot'], topology=row['topology'].hex(),
                                baseline=row['payload'].hex(), seeded=payload.hex(), alternate=alternate.hex(),
                                source_handle=row['handle'], source_weapon=row['weapon'],
                                fields=row['fields'], original_common=row['original_common'],
                                version=65538 if high1 else 2)
    return dict(actor=document['actor'], first=first, first_read=first_read, endpoint=endpoint, restore=restore,
                weapon=weapon, item_definition=item_definition, original_actor=source_actor['catalog'],
                changed_common_fields=dict(changes), witnesses=witnesses)


def write_variant(p, cases, writer, variant, directory):
    directory.mkdir()
    source = Path(p.demo['path'])
    cid = class_id(source.read_bytes(), 'CCSPlayerPawn')
    writes, expected, restore_queries, scopes = [], [], [], []
    per_actor = {}
    for case in cases:
        pawn = case['actor']['pawn']
        serial = case['actor']['pawn_wire'] >> 14
        scopes.append((pawn, case['first'], case['restore']))
        restore_queries.append(dict(tick=case['restore'], entity_id=pawn, class_id=cid, serial=serial,
                                    field_paths=[[9, 35]]))
        per_actor[pawn] = {}
        for label in range(case['first'], case['restore']+1):
            w = case['witnesses'][label]
            payload = bytes.fromhex(w[variant])
            if label < case['restore']:
                row = dict(tick=label, pawn=pawn, serial=serial, slot=w['slot'],
                           topology=bytes.fromhex(w['topology']), payload=payload)
                expected.append(row)
                per_actor[pawn][label] = row
            fields = [([9, 35], 'i32', w['version']), ([9, 33], 'u32', len(payload))]
            fields.extend(([9, 33, i], 'u32', value) for i, value in enumerate(payload))
            writes.extend(dict(tick=label, entity_index=pawn, class_id=cid, serial=serial, field_path=path,
                               value=dict(type=kind, value=value)) for path, kind, value in fields)
    schedule = directory/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=sorted(writes, key=lambda row: row['tick']))), encoding='utf8')
    candidate = directory/'candidate.dem'
    result = subprocess.run([writer['path'], '--replace-existing-delta-writes', str(source), str(schedule),
                             str(candidate)], capture_output=True, timeout=180)
    (directory/'scheduler.log').write_bytes(result.stdout + result.stderr)
    result.check_returncode()
    post_rows = {}
    temporary = [schedule]
    for case in cases:
        pawn = case['actor']['pawn']
        raw = directory/f'output-pose-{pawn}.csv'
        subprocess.run([str(p.tools.tool('demo-writer')), 'pose', str(candidate), '--entity', str(pawn),
                        '--from', '1', '--to', str(p.last), '--output', str(raw)],
                       capture_output=True, check=True, timeout=180)
        post_rows[pawn] = restored_poses(directory.parent/f'base-pose-{pawn}.csv', raw,
                                        per_actor[pawn], case['restore'])
        temporary.append(raw)
    checks = audit(p.tools, source, candidate, expected, class_id=cid, target_version=65538,
                   scopes=scopes, last_tick=p.last, out=directory)
    restore_query = directory/'temporary-restore-query.json'
    restore_query.write_text(json.dumps(dict(queries=restore_queries)), encoding='utf8')
    restored = json.loads(subprocess.check_output([str(p.tools.tool('audit-entity-fields')), str(candidate),
                                                   str(restore_query)], timeout=120))
    io.require(len(restored) == len(cases) and
               {(r['tick'], r['entity_id'], r['value']) for r in restored} ==
               {(c['restore'], c['actor']['pawn'], 'I32(2)') for c in cases}, 'Low2 restoration differs')
    return dict(candidate=pin_demo(candidate), checks=checks, post_restore_rows=post_rows,
                scheduled_fields=len(writes), temporary_files=[io.pin(x) for x in temporary+[restore_query]]
                + [checks['temporary_query']])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('role-audit', 'action-trace', 'history-plan', 'writer', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--writer-sha256', required=True)
    parser.add_argument('--case', nargs=4, action='append', required=True,
                        metavar=('PAWN', 'SWITCH', 'WEAPON', 'ITEM_DEFINITION'))
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    specs = [(int(pawn), int(switch), weapon, int(item)) for pawn, switch, weapon, item in args.case]
    io.require(len({row[0] for row in specs}) == len(specs), 'One interval per distinct pawn required')
    projection = Projection(args.role_audit, args.action_trace, args.history_plan)
    static_ref = projection.audit['cache_static_audit']
    static = pinned_document(static_ref)
    io.require(static['cached_pose_read_bypassed_at_weight_one_or_hand_flag'] and static['high1_lookup_can_allocate']
               and static['cache_entry_update_still_reachable'] and static['client'] == projection.contexts.client
               and all(key.startswith('aim_weight') for key in static['input_counts']),
               'Current cache branch and standalone-cache-task census required')
    writer = io.pin(args.writer)
    io.require(writer['sha256'] == args.writer_sha256.upper(), 'Exact indexed writer required')
    projection.dependencies.extend((static_ref, writer))
    original = pinned_document(projection.audit['original'])
    args.out.mkdir()
    cases = [project_case(projection, original, spec, args.out) for spec in specs]
    variants = {role: write_variant(projection, cases, writer, role, args.out/role)
                for role in ('seeded', 'alternate')}
    projection.check_unchanged()
    report = dict(schema='continuous-r22-aim-cache-cohort.2000947.v1', producer=io.pin(__file__),
                  baseline=projection.demo, cases=cases, variants=variants, candidate_contexts={
                      'low2': projection.context, 'high1': dict(projection.context, recipe_version=65538)},
                  seeded_id=SEED, alternate_id=ALTERNATE, dependencies=projection.dependencies,
                  temporary_files=[io.pin(args.out/f"base-pose-{c['actor']['pawn']}.csv") for c in cases],
                  conversion_qualified=False, promoted=False)
    output = args.out/'result.json'
    with output.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(output), variants={k: v['candidate'] for k, v in variants.items()},
                          cases=[(c['actor']['pawn'], c['first_read'], c['endpoint']) for c in cases])))


if __name__ == '__main__':
    main()
