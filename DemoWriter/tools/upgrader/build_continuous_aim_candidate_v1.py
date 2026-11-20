"""Emit and verify the history-backed Aim spans throughout the r22 demo."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import csv
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import re
import struct
import subprocess

from .aim_payload_builder_2000943_v1 import build
from .audit_body_aim_wire_bits_v1 import audit as audit_bits
from .audit_external_player_state_v1 import class_id
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, one_field, payload, wire
from .numeric_evidence_destination_2000947_v1 import pin as pin_large
from .numeric_report_io_v1 import document
from .plan_continuous_aim_cache_v1 import plan_actor
from .project_continuous_body_aim_v1 import Projection, io, pinned_document


CACHE_ID = 7
HIGH1 = 65538
VERSION = (9, 35)
LENGTH = (9, 33)
SLOT = (9, 34)


def following_publications(spans, labels):
    active = {label for span in spans for label in range(span['first'], span['last']+1)}
    following = {}
    for span in spans:
        index = bisect_right(labels, span['last'])
        label = labels[index] if index < len(labels) else None
        following[span['last']] = label
    restores = {label for label in following.values() if label is not None and label not in active}
    return active, following, restores


def pose_payload(row):
    return bytes(int(row['b'+str(i)]) for i in range(int(row['payload_len'] or 0)))


def pose_metadata(row):
    # The CSV exporter widens every row's header to the largest vector in that
    # export. Compare each actual vector separately from the other columns.
    return {key: value for key, value in row.items() if not (key.startswith('b') and key[1:].isdigit())}


def ask(reader, demo, path, class_num, fields):
    queries = [dict(tick=tick, entity_id=wire_id & 0x3fff, serial=wire_id >> 14,
                    class_id=class_num, field_paths=paths)
               for (wire_id, tick), paths in sorted(fields.items())]
    path.write_text(json.dumps(dict(queries=queries), separators=(',', ':')), encoding='utf8')
    raw = subprocess.check_output([reader['path'], str(demo), str(path)], timeout=180)
    io.require(len(raw) < 32*1024**2, 'Bounded field readback required')
    records = defaultdict(dict)
    for row in json.loads(raw):
        key = (row['entity_id'] | row['serial'] << 14, row['tick'])
        field = tuple(row['field_path'])
        meta = (row['source_frame_ordinal'], row['source_frame_command'])
        io.require(row['class_id'] == class_num and key in fields and field in fields[key]
                   and field not in records[key, meta], 'Unexpected physical field readback')
        records[key, meta][field] = row['value']
    io.require({key for key, _ in records} == fields.keys() and
               all(values.keys() == set(fields[key]) for (key, _), values in records.items()),
               'Every requested resident field must be read back')
    return records


def append_writes(out, key, version, values, class_num, count):
    wire_id, tick = key
    prefix = (f'{{"tick":{tick},"entity_index":{wire_id & 0x3fff},"class_id":{class_num},'
              f'"serial":{wire_id >> 14},"field_path":')
    items = [f'[9,35],"value":{{"type":"i32","value":{version}}}}}',
             f'[9,33],"value":{{"type":"u32","value":{len(values)}}}}}']
    items.extend(f'[9,33,{i}],"value":{{"type":"u32","value":{v}}}}}' for i, v in enumerate(values))
    if count:
        out.write(',')
    out.write(','.join(prefix + item for item in items))
    return len(items)


def read_restore_headers(records):
    result = {}
    for (key, _), values in records.items():
        length, slot = (int(values[field][4:-1]) for field in (LENGTH, SLOT))
        version = int(values[VERSION][4:-1])
        io.require(values[LENGTH] == f'U32({length})' and values[SLOT] == f'U32({slot})'
                   and values[VERSION] == f'I32({version})'
                   and ((version == 0 and length == 0) or (version == 2 and 0 < length <= 512)),
                   'Expected original reset or low2 resident state')
        state = (version, length, slot)
        io.require(result.setdefault(key, state) == state, 'Boundary packet copies disagree')
    return result


def verify_poses(base, candidate, edited, all_restores):
    restored = set()
    seen = set()
    unchanged = 0
    with base.open(newline='') as lhs, candidate.open(newline='') as rhs:
        for left, right in zip_longest(csv.DictReader(lhs), csv.DictReader(rhs)):
            io.require(left is not None and right is not None and left['tick'] == right['tick'],
                       'Complete matching pose histories required')
            label = int(left['tick'])
            if label in edited:
                row = edited[label]
                io.require(right['life_state'] == left['life_state'] == '0' and
                           int(right['slot']) == row['slot'] and bytes.fromhex(right['topology_hex']) == row['topology']
                           and pose_payload(right) == row['payload'], f'High1 recipe differs at label {label}')
                seen.add(label)
            else:
                if label in all_restores:
                    left.pop('writes')
                    right.pop('writes')
                    restored.add(label)
                io.require(pose_payload(left) == pose_payload(right) and pose_metadata(left) == pose_metadata(right),
                           f'Complementary pose differs at label {label}')
                unchanged += 1
    io.require(seen == edited.keys() and restored == all_restores, 'Complete edit and restoration readback required')
    return unchanged


def without_entity_messages(frame):
    blob = payload(frame)
    full = frame[1] & ~64 == 13
    snapshot = tuple(raw for tag, typ, _, raw in wire.fields(blob) if (tag, typ) != (2, 2)) if full else ()
    packet = one_field(blob, 2) if full else blob
    outer = tuple(raw for tag, typ, _, raw in wire.fields(packet) if (tag, typ) != (3, 2))
    messages = tuple((m[0], None if m[0] == 55 else bytes(m[1]))
                     for m in wire.messages(one_field(packet, 3)))
    return snapshot, outer, messages


def verify_packets(source, candidate, writable):
    counts = Counter()
    for before, after in zip(wire.frames(source.read_bytes()), wire.frames(candidate.read_bytes()), strict=True):
        command = before[1] & ~64
        io.require((command, before[2]) == (after[1] & ~64, after[2]), 'Original frame order or labels changed')
        if before[4] != after[4]:
            io.require(command in (7, 13) and before[2] in writable and
                       without_entity_messages(before) == without_entity_messages(after),
                       f'Unexpected packet or non-entity message change at {before[2]}')
            counts[command] += 1
    io.require(counts[7] > 0 and counts[13] == 1, 'Expected delta writes and one modified checkpoint')
    return dict(counts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('emission-plan', 'action-trace', 'history-plan', 'writer', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--writer-sha256', required=True)
    parser.add_argument('--previous-build', type=Path)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    plan_ref, plan = document(args.emission_plan)
    io.require(plan['schema'] == 'continuous-r22-aim-cache-emission-plan.2000947.v1', 'Exact emission plan required')
    projector = Projection
    previous_build = None
    policy = plan.get('projection_policy')
    if policy is not None:
        from functools import partial
        from .project_observable_aim_2000947_v1 import ObservableProjection, POLICY, BRIDGE_POLICY
        io.require(policy in (POLICY, BRIDGE_POLICY) and args.previous_build is not None,
                   'Reference build required for expansion')
        projector = partial(ObservableProjection, bridge_knife_draws=policy == BRIDGE_POLICY)
        previous_ref, previous_build = document(args.previous_build)
        io.require(previous_build['emission_plan'] == plan['prior_plan'] and
                   pin_demo(previous_build['candidate']['path']) == previous_build['candidate'],
                   'Exact earlier high1 candidate required')
    else:
        io.require(args.previous_build is None, 'Previous-build audit applies only to an expanded plan')
    projection = projector(Path(plan['role_audit']['path']), args.action_trace, args.history_plan)
    io.require(projection.audit_ref == plan['role_audit'] and projection.demo == plan['source'],
               'Exact playback base and audited rules required')
    original = pinned_document(projection.audit['original'])
    reader = original['packet_reader']
    writer = io.pin(args.writer)
    io.require(writer['sha256'] == args.writer_sha256.upper(), 'Exact indexed writer required')
    projection.dependencies.extend((plan_ref, reader, writer, projection.audit['cache_static_audit']))
    if previous_build:
        io.require(plan['installed_knife_witness'] == projection.witness, 'Installed subtype binding changed')
        projection.dependencies.extend((previous_ref, previous_build['candidate']))
    io.require(io.pin(reader['path']) == reader, 'Exact packet-indexed readback tool required')
    labels = sorted(projection.clock)
    checkpoints = set(original['checkpoints'])
    io.require(checkpoints == set(plan['source_checkpoints']) and len(checkpoints) == 2,
               'Exact source checkpoint boundaries required')
    source = Path(projection.demo['path'])
    cid = class_id(source.read_bytes(), 'CCSPlayerPawn')
    args.out.mkdir()
    query = args.out/'temporary-query.json'
    active, following, restores = {}, {}, {}
    for actor_plan in plan['actors']:
        pawn = actor_plan['actor']['pawn']
        active[pawn], following[pawn], restores[pawn] = following_publications(actor_plan['spans'], labels)
    all_actor_ids = {a['actor']['pawn']: a['actor']['pawn_wire'] for a in plan['actors']}
    restore_paths = {(all_actor_ids[pawn], t): [VERSION, LENGTH, SLOT] for pawn, ts in restores.items() for t in ts}
    base_restores = ask(reader, source, query, cid, restore_paths)
    restore_headers = read_restore_headers(base_restores)
    context = dict(projection.context, recipe_version=HIGH1)
    expected, scope, actors = {}, [], []
    prior_actors = {a['actor']['pawn']: a for a in previous_build['actors']} if previous_build else {}
    schedule = args.out/'temporary-schedule.json'
    total = 0
    temporary = []
    with schedule.open('x', encoding='utf8', newline='\n') as stream:
        stream.write('{"writes":[')
        for actor_plan in plan['actors']:
            actor = actor_plan['actor']
            pawn, wire_id = actor['pawn'], actor['pawn_wire']
            raw = args.out/f'temporary-base-{pawn}.csv'
            rows = projection.actor_rows(pawn, raw)
            temporary.append(raw)
            planned = plan_actor(rows, checkpoints)
            io.require(actor == projection.actors[pawn]['actor'] and len(rows) == actor_plan['admitted']
                       and all(planned[key] == actor_plan[key] for key in planned)
                       and len(active[pawn]) == actor_plan['eligible_labels'], 'Source span plan did not reproduce')
            lhs = {}
            with raw.open(newline='') as baseline:
                for row in csv.DictReader(baseline):
                    t = int(row['tick'])
                    if t in restores[pawn]:
                        lhs[t] = pose_payload(row)
            io.require(lhs.keys() == restores[pawn], 'Every baseline restoration needs a physical pose row')
            digest = hashlib.sha256()
            old_digest = hashlib.sha256()
            previous = prior_actors.get(pawn)
            previous_labels = {t for span in previous['spans'] for t in range(span['first'], span['last']+1)} if previous else set()
            io.require(previous_labels <= active[pawn], 'Expansion dropped an earlier high1 recipe')
            for label in sorted(active[pawn] | restores[pawn]):
                key = (wire_id, label)
                if label in active[pawn]:
                    row = rows[label]
                    result = build(row['topology'], row['payload'], projection.context,
                                   dict(row['fields'], **{'member70.raw6': CACHE_ID}))
                    io.require(result['context'] == context and result['opaque_suffix_preserved']
                               and result['non_target_fields_preserved'], 'Exact high1 extension required')
                    target = result['payload']
                    expected[key] = dict(version=HIGH1, payload=target, slot=row['slot'], topology=row['topology'])
                    hashed_row = struct.pack('<iI', label, len(target))+row['topology']+target
                    digest.update(hashed_row)
                    if label in previous_labels:
                        old_digest.update(hashed_row)
                else:
                    version, n, slot = restore_headers[key]
                    target = lhs[label]
                    io.require(len(target) == n, 'Baseline restoration vector differs from its resident length')
                    expected[key] = dict(version=version, payload=target, slot=slot)
                version = expected[key]['version']
                # The existing version-zero publication already clears its
                # complete vector. Leave its exact physical writes intact.
                if version != 0:
                    total += append_writes(stream, key, version, target, cid, total)
            if previous:
                io.require(old_digest.hexdigest().upper() == previous['high1_digest'],
                           'Expansion changed an earlier high1 recipe')
            cuts = [dict(first=s['first'], last=s['last'], next_publication=following[pawn][s['last']])
                    for s in actor_plan['spans']]
            scope.extend((pawn, s['first'], s['last']) for s in actor_plan['spans'])
            scope.extend((pawn, t, t) for t in restores[pawn] if restore_headers[wire_id, t][0] != 0)
            actors.append(dict(actor=actor, spans=cuts, high1_labels=len(active[pawn]),
                               high1_digest=digest.hexdigest().upper(), restored_labels=sorted(restores[pawn])))
            print(f'Encoded pawn {pawn}: {len(active[pawn])} high1 publications', flush=True)
        stream.write(']}\n')
    schedule_ref = pin_large(schedule)
    io.require(len(expected) - len(restore_headers) == plan['eligible_labels'],
               'Every eligible living publication must be emitted')
    candidate = args.out/'candidate.dem'
    run = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                          str(source), str(schedule), str(candidate)], capture_output=True, timeout=600)
    (args.out/'scheduler.log').write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    io.require(re.search(rb'applied (\d+) scheduled entity-field writes', run.stdout).group(1)
               == str(total).encode(), 'Writer applied-count mismatch')
    io.require(pin_large(schedule) == schedule_ref, 'Scheduled writes changed during patching')
    print(f'Wrote candidate with {total} scheduled scalars', flush=True)
    for summary in actors:
        pawn, wire_id = (summary['actor'][k] for k in ('pawn', 'pawn_wire'))
        raw = args.out/f'temporary-output-{pawn}.csv'
        subprocess.run([str(projection.tools.tool('demo-writer')), 'pose', str(candidate), '--entity', str(pawn),
                        '--from', '1', '--to', str(projection.last), '--output', str(raw)],
                       capture_output=True, check=True, timeout=180)
        temporary.append(raw)
        summary['unchanged_pose_rows'] = verify_poses(args.out/f'temporary-base-{pawn}.csv', raw,
                                                     {t: expected[wire_id, t] for t in active[pawn]}, restores[pawn])
    boundary_keys = {(a['actor']['pawn_wire'], t) for a in actors for span in a['spans']
                     for t in (span['first'], span['last'])} | restore_headers.keys()
    versions = []
    for subset_start in range(0, len(expected), 6000):
        keys = sorted(expected)[subset_start:subset_start+6000]
        records = ask(reader, candidate, query, cid, {key: [VERSION] for key in keys})
        io.require(all(fields[VERSION] == f"I32({expected[key]['version']})" for (key, _), fields in records.items()),
                   'Resident recipe version differs')
        versions.extend((key, meta) for key, meta in records)
    physical = Counter(key for key, _ in versions)
    checkpoint = next(t for t in checkpoints if t > min(labels))
    at_checkpoint = {key for key in expected if key[1] == checkpoint}
    io.require(at_checkpoint and all(physical[key] == 2 for key in at_checkpoint)
               and all(physical[key] == 1 for key in expected if key not in at_checkpoint),
               'Both physical checkpoint copies and every ordinary resident version required')
    io.require(all({meta[1] for observed, meta in versions if observed == key} == {7, 13}
                   for key in at_checkpoint), 'Checkpoint and delta must each carry the same version')
    boundaries = {}
    for key in boundary_keys:
        row = expected[key]
        paths = [VERSION, LENGTH, SLOT] + [(9, 33, i) for i in range(len(row['payload']))]
        if 'topology' in row:
            paths.append((9, 32, row['slot'], 0))
        boundaries[key] = paths
    boundary_records = ask(reader, candidate, query, cid, boundaries)
    for (key, _), fields in boundary_records.items():
        row = expected[key]
        actual = bytes(int(fields[9, 33, i][4:-1]) for i in range(len(row['payload'])))
        io.require(actual == row['payload'] and fields[VERSION] == f"I32({row['version']})"
                   and fields[LENGTH] == f'U32({len(actual)})' and fields[SLOT] == f"U32({row['slot']})",
                   f'Resident boundary differs for {key}')
        if 'topology' in row:
            value = fields[9, 32, row['slot'], 0]
            io.require(bytes(json.loads(value[7:-1])) == row['topology'], 'Physical boundary topology differs')
    temporary.append(query)
    counts = verify_packets(source, candidate, {t for pawn, first, last in scope for t in range(first, last+1)})
    events = event_rows(source)
    io.require(event_rows(candidate) == events, 'Source event sequence changed')
    before = audit_bits(projection.tools.tool('demo-writer'), source, args.out/'bits-base.stderr.log',
                        last=projection.last, targets=scope)
    after = audit_bits(projection.tools.tool('demo-writer'), candidate, args.out/'bits-output.stderr.log',
                       last=projection.last, targets=scope)
    io.require(before == after, 'Complementary entity wire fields changed')
    for command, flags in [('verify', []), ('roundtrip', ['--limit', '100000000', '--include-full-packets'])]:
        run = subprocess.run([str(projection.tools.tool('demo-writer')), command, *flags, str(candidate)],
                             capture_output=True, timeout=180)
        (args.out/(command+'.log')).write_bytes(run.stdout+run.stderr)
        run.check_returncode()
    projection.check_unchanged()
    report = dict(schema='continuous-r22-aim-candidate.2000947.v1', producer=io.pin(__file__),
                  baseline=projection.demo, candidate=pin_demo(candidate), emission_plan=plan_ref,
                  candidates_context=dict(low2=projection.context, high1=context), cache_id=CACHE_ID,
                  actors=actors, high1_labels=plan['eligible_labels'], retained_original_living_recipes=
                  plan['living']-plan['eligible_labels'], scheduled_scalars=total, version_readbacks=len(versions),
                  checkpoint_label=checkpoint, checkpoint_high1_pawns=len(at_checkpoint),
                  boundary_readback_count=len(boundary_records), changed_frame_kinds=counts,
                  restored_low2=len([row for row in restore_headers.values() if row[0] == 2]),
                  unchanged_zero_resets=len([row for row in restore_headers.values() if row[0] == 0]),
                  complementary_wire_digest=before, events_preserved=len(events), dependencies=projection.dependencies,
                  temporary_files=[schedule_ref]+[io.pin(path) for path in temporary],
                  observable_projection_policy=policy, previous_high1_payload_digests_preserved=bool(previous_build),
                  conversion_qualified=False, promoted=False)
    out = args.out/'result.json'
    with out.open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2)
        file.write('\n')
    print(json.dumps(dict(report=io.pin(out), candidate=report['candidate'], high1_labels=report['high1_labels'])))


if __name__ == '__main__':
    main()
