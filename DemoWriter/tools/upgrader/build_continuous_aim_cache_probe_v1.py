"""Construct a source-derived high1 window through its first cached blend."""
import argparse
import csv
from itertools import zip_longest
import json
from pathlib import Path
import subprocess

from .aim_payload_builder_2000943_v1 import build
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .project_continuous_body_aim_v1 import Projection, io, pinned_document


def reads_cached_pose(row):
    fields = row['fields']
    return 0 < fields['member80.raw8'] < 255 and not fields['member94.raw1']


def require_entry(rows, first_read):
    first, last = first_read - 3, first_read + 3
    io.require(all(tick in rows for tick in range(first, last + 1)), 'Complete admitted source history required')
    for tick in range(first, first_read):
        r = rows[tick]
        f = r['fields']
        io.require((f['member80.raw8'] == 255 or f['member94.raw1']) and
                   all(f[key] == original for key, original in r['original_common'].items()),
                   'Every leading recipe must bypass the prior pose and preserve existing common Aim fields')
    io.require(all(reads_cached_pose(rows[tick]) for tick in range(first_read, last + 1)),
               'Positive intermediate weight and a clear hand flag required through the first blend')
    return first, last


def restored_poses(base_csv, target_csv, expected, restored_at):
    restore = post = 0
    with base_csv.open(newline='') as left, target_csv.open(newline='') as right:
        for base, target in zip_longest(csv.DictReader(left), csv.DictReader(right)):
            io.require(base is not None and target is not None and base['tick'] == target['tick'],
                       'Complete matching pawn pose labels required')
            label = int(base['tick'])
            if label in expected:
                payload = bytes(int(target['b' + str(i)]) for i in range(int(target['payload_len'])))
                row = expected[label]
                io.require(payload == row['payload'] and target['slot'] == str(row['slot'])
                           and bytes.fromhex(target['topology_hex']) == row['topology'],
                           'Changed pose does not match the encoded vector')
            else:
                if label == restored_at:
                    restore += 1
                    base.pop('writes')
                    target.pop('writes')
                io.require(base == target, f'Unexpected complementary pose difference at {label}')
                post += label >= restored_at
    io.require(restore == 1 and post > 1, 'Restoration and downstream pose checks required')
    return post


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ('role-audit', 'action-trace', 'history-plan', 'writer', 'out'):
        parser.add_argument('--' + flag, required=True, type=Path)
    parser.add_argument('--writer-sha256', required=True)
    parser.add_argument('--pawn', required=True, type=int)
    parser.add_argument('--first-read', required=True, type=int)
    parser.add_argument('--cache-id', required=True, type=int, choices=range(1, 64))
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    p = Projection(args.role_audit, args.action_trace, args.history_plan)
    static = pinned_document(p.audit['cache_static_audit'])
    io.require(static['cached_pose_read_bypassed_at_weight_one_or_hand_flag'] and static['high1_lookup_can_allocate']
               and static['cache_entry_update_still_reachable'] and static['client'] == p.contexts.client
               and all(key.startswith('aim_weight') for key in static['input_counts']),
               'Current cache branch and standalone-cache-task census required')
    p.dependencies.append(p.audit['cache_static_audit'])
    writer = io.pin(args.writer)
    io.require(writer['sha256'] == args.writer_sha256.upper(), 'Exact indexed writer required')
    p.dependencies.append(writer)
    source = Path(p.demo['path'])
    pawn = args.pawn
    actor = p.actors[pawn]['actor']
    cid = class_id(source.read_bytes(), 'CCSPlayerPawn')
    serial = actor['pawn_wire'] >> 14
    args.out.mkdir()
    raw_base = args.out/'temporary-base-pose.csv'
    raw_output = args.out/'temporary-output-pose.csv'
    rows = p.actor_rows(pawn, raw_base)
    first, last = require_entry(rows, args.first_read)
    restore = last + 1
    before = first - 1
    io.require(before in rows and restore in rows, 'Admitted before and restoration labels required')
    expected = {}
    witnesses = {}
    writes = []
    for tick in range(before, restore + 1):
        row = rows[tick]
        payload = row['payload']
        patched = first <= tick <= last
        if patched:
            values = dict(row['fields'], **{'member70.raw6': args.cache_id})
            result = build(row['topology'], payload, p.context, values)
            io.require(result['context']['recipe_version'] == 65538 and result['opaque_suffix_preserved']
                       and result['non_target_fields_preserved'], 'Exact high1 extension required')
            payload = result['payload']
            expected[tick] = dict(tick=tick, pawn=pawn, serial=serial, slot=row['slot'],
                                  topology=row['topology'], payload=payload)
        witnesses[tick] = dict(label=tick, slot=row['slot'], topology=row['topology'].hex(),
                               baseline=row['payload'].hex(), output=payload.hex(), header=row['header'],
                               observed_source_weapon=row['weapon'], observed_source_handle=row['handle'],
                               fields=row['fields'], previous_common=row['original_common'],
                               recipe_version=65538 if patched else 2,
                               witnesses_prior_pose_read=patched and reads_cached_pose(row))
        if tick == before:
            continue
        for path, kind, value in [([9, 35], 'i32', witnesses[tick]['recipe_version']),
                                  ([9, 33], 'u32', len(payload)),
                                  *[([9, 33, i], 'u32', val) for i, val in enumerate(payload)]]:
            writes.append(dict(tick=tick, entity_index=pawn, class_id=cid, serial=serial,
                               field_path=path, value=dict(type=kind, value=value)))
    schedule = args.out/'schedule.json'
    with schedule.open('x', encoding='utf8') as stream:
        json.dump(dict(writes=writes), stream)
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'], '--replace-existing-delta-writes', str(source), str(schedule),
                          str(candidate)], capture_output=True, timeout=180)
    (args.out/'scheduler.log').write_bytes(run.stdout + run.stderr)
    run.check_returncode()
    subprocess.run([str(p.tools.tool('demo-writer')), 'pose', str(candidate), '--entity', str(pawn),
                    '--from', '1', '--to', str(p.last), '--output', str(raw_output)],
                   check=True, capture_output=True, timeout=180)
    post = restored_poses(raw_base, raw_output, expected, restore)
    checks = audit(p.tools, source, candidate, list(expected.values()), class_id=cid, target_version=65538,
                   scopes=[(pawn, first, restore)], last_tick=p.last, out=args.out)
    final_query = args.out/'temporary-restore-query.json'
    with final_query.open('x', encoding='utf8') as stream:
        json.dump(dict(queries=[dict(tick=restore, entity_id=pawn, class_id=cid, serial=serial,
                                    field_paths=[[9, 35]])]), stream)
    readback, = json.loads(subprocess.check_output([str(p.tools.tool('audit-entity-fields')), str(candidate),
                                                    str(final_query)], timeout=120))
    io.require(readback['value'] == 'I32(2)', 'Restore the original low2 context immediately after the probe')
    p.check_unchanged()
    report = dict(schema='continuous-r22-aim-cache-probe.2000947.v1', producer=io.pin(__file__),
                  source=p.demo, candidate=pin_demo(candidate), base_role_audit=p.audit_ref, actor=actor,
                  source_context=p.context, target_context=dict(p.context, recipe_version=65538),
                  first_publication=first, first_dependent_publication=args.first_read, last_publication=last,
                  restoration_label=restore, cache_id=args.cache_id, complete_post_restore_pose_rows=post,
                  witnesses=witnesses, checks=checks, scheduled_fields=len(writes), dependencies=p.dependencies,
                  temporary_files=[io.pin(path) for path in (raw_base, raw_output, schedule, final_query)]
                                  + [checks['temporary_query']],
                  native_entry_and_seek_qualified=False, conversion_qualified=False, promoted=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), candidate=report['candidate'], interval=[first, last],
                          first_dependent=args.first_read, restored_at=restore)))


if __name__ == '__main__':
    main()
