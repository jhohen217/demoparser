"""Apply source timing with one tick's audit rows and writes resident at a time."""
from collections import Counter, defaultdict
from contextlib import closing
from itertools import chain, groupby
import json
import mmap
from operator import itemgetter
import os
from pathlib import Path
import subprocess

from .build_legacy_timing_timeline_pilot_v1 import reset_disposition, timeline
from .build_viewmodel_draw_timing_v1 import f32
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, pin_large_file
from .extract_legacy_action_intents_v1 import scalar, serializer_paths
from .extract_legacy_timing_signals_v1 import SOURCE_TIMING_JSON_LIMIT
from .external_cs2_upgrader_v1 import one_field, payload, source_weapon_events, wire
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups
from .timing_signal_deltas_v1 import expand_signals


ABSENT = '<absent/default>'
SCALARS = ('m_iWeaponGameplayAnimState', 'm_flWeaponGameplayAnimStateTimestamp')
OWNERS = ('m_hOwnerEntity', 'm_hParent')
MAX_SCHEDULE = 1024**3


def compact(value):
    return json.dumps(value, separators=(',', ':'), allow_nan=False)


def load_actors(trace, pawn_class):
    actors = []
    for entry in trace['actors']:
        ref, actor = io.document(entry['trace']['path'], maximum=SOURCE_TIMING_JSON_LIMIT)
        io.require(ref == entry['trace'] and actor['actor'] == entry['actor'], 'Actor trace changed')
        ref, source = io.document(actor['source_signals']['path'], maximum=SOURCE_TIMING_JSON_LIMIT)
        io.require(ref == actor['source_signals'] and source['actor'] == actor['actor'], 'Actor signals changed')
        pawn, handle = actor['actor']['pawn'], actor['actor']['pawn_wire']
        io.require(handle & 16383 == pawn, 'Exact source pawn identity required')
        actors.append(((pawn, pawn_class, handle >> 14), handle, actor, source['changes']))
    io.require(actors and len({identity[0] for identity, _, _, _ in actors}) == len(actors),
               'Unique actor generations required')
    return actors


def actor_rows(actor, changes, actor_ticks, full_opening):
    rows = zip(timeline(actor, actor_ticks), expand_signals(changes, actor_ticks), strict=True)
    if full_opening or actor_ticks[0] != 1:
        yield from rows
    else:
        first, observation = next(rows)
        yield dict(first, tick=0), dict(observation, tick=0)
        yield first, observation
        yield from rows


def ordered_rows(actors, ticks, full_opening):
    all_ticks = ([0] if not full_opening else []) + ticks
    streams = []
    for _, _, actor, changes in actors:
        a_first = actor.get('first_tick', actor['spans'][0]['start'])
        a_last = actor.get('last_tick', actor['spans'][-1]['end'])
        a_ticks = [t for t in ticks if a_first <= t <= a_last]
        it = iter(actor_rows(actor, changes, a_ticks, full_opening))
        streams.append([it, next(it, None)])
    for tick in all_ticks:
        group = []
        for slot in streams:
            item = slot[1]
            if item is not None and item[0]['tick'] == tick:
                group.append(item)
                slot[1] = next(slot[0], None)
            else:
                group.append(None)
        yield tick, group
    io.require(all(slot[1] is None for slot in streams), 'Unconsumed actor timeline rows')


def weapon_paths(base, schema_reader, classes, generations):
    paths = {}
    weapons = {}
    for raw_handle, gen in generations.items():
        handle = int(raw_handle)
        entity, cls, serial = gen['entity'], classes[gen['class_name']], gen['serial']
        io.require(handle == entity | serial << 14, 'Exact source weapon identity required')
        if cls not in paths:
            mapping = serializer_paths(schema_reader, base, gen['class_name'], SCALARS + OWNERS)
            io.require(all(name in mapping for name in SCALARS) and any(name in mapping for name in OWNERS),
                       'Target gameplay or ownership schema incomplete: '+gen['class_name'])
            paths[cls] = (tuple(tuple(mapping[n]) for n in SCALARS),
                          tuple(tuple(mapping[n]) for n in OWNERS if n in mapping))
        weapons[handle] = ((entity, cls, serial), *paths[cls])
    return weapons


def plans(actors, ticks, checkpoints, timing, active, weapons, lifetimes):
    """Emit only sparse writes and the evidence needed at this exact packet label."""
    full_opening = 0 in checkpoints
    previous = [None] * len(actors)
    touched = [set() for _ in actors]
    for tick, group in ordered_rows(actors, ticks, full_opening):
        guards, ownership, resets, writes, vectors = {}, {}, {}, {}, []

        def write(identity, path, kind, value):
            key = identity, path
            io.require(key not in writes, f'Conflicting writes at {tick}: {key}')
            writes[key] = kind, value

        built = 0
        for index, ((identity, pawn, _, _), pair) in enumerate(zip(actors, group, strict=True)):
            if pair is None:
                if touched[index]:
                    for handle in sorted(touched[index]):
                        target, fields, owner_paths = weapons[handle]
                        if lifetimes.present(tick, target):
                            resets.setdefault(target, (set(), fields, owner_paths))[0].add(pawn)
                    touched[index].clear()
                previous[index] = None
                continue
            row, observed = pair
            io.require(row['tick'] == observed['tick'] == tick, 'Source rows not aligned')
            io.require(lifetimes.present(tick, identity), f'Target pawn {identity} absent at {tick}')
            if tick != 0:
                guards[identity, timing] = ABSENT
                guards[identity, active] = observed['handle']
            accepted = row['status'] == 'built_pending_native'
            data = bytes.fromhex(row['hex']) if accepted else b''
            old = previous[index]
            force = old is None or tick in checkpoints
            if force or len(data) != len(old):
                write(identity, timing, 'u32', len(data))
            for offset, byte in enumerate(data):
                if force or offset >= len(old) or old[offset] != byte:
                    write(identity, (*timing, offset), 'u32', byte)
            vectors.append((identity, data, len(old) if old is not None and len(old) > len(data) else len(data)))
            previous[index] = data

            if accepted:
                io.require(row['handle'] == observed['handle'] and (observed['pawn'].get('m_iHealth') or 0) > 0
                           and observed['pawn'].get('m_lifeState') == 0, 'Source active/alive binding changed')
                built += tick != 0
                target, _, owner_paths = weapons[row['handle']]
                if tick != 0:
                    io.require(target not in ownership, f'Conflicting active owners for {target} at {tick}')
                    ownership[target] = pawn, owner_paths
                subjects = [(row['handle'], row['state'])]
                if row['outgoing_handle'] is not None:
                    subjects.append((row['outgoing_handle'], row['outgoing_state']))
                for handle, state in subjects:
                    target, fields, _ = weapons[handle]
                    io.require(lifetimes.present(tick, target), f'Target weapon {target} absent at {tick}')
                    write(target, fields[0], 'u32', state)
                    write(target, fields[1], 'f32', f32(row['timestamp']))
                    touched[index].add(handle)
            elif touched[index]:
                for handle in sorted(touched[index]):
                    target, fields, owner_paths = weapons[handle]
                    if lifetimes.present(tick, target):
                        resets.setdefault(target, (set(), fields, owner_paths))[0].add(pawn)
                touched[index].clear()
        yield tick, guards, ownership, resets, writes, vectors, built


def query_rows(tick, keys):
    grouped = defaultdict(list)
    for identity, path in sorted(set(keys)):
        grouped[identity].append(path)
    for (entity, cls, serial), paths in grouped.items():
        yield dict(tick=tick, entity_id=entity, class_id=cls, serial=serial, field_paths=paths)


def base_keys(guards, owners, resets):
    yield from guards
    for identity, (_, paths) in owners.items():
        for path in paths:
            yield identity, path
    for identity, (_, fields, paths) in resets.items():
        for path in (*fields, *paths):
            yield identity, path


def grouped_audit(rows, counters):
    for tick, group in groupby(rows, key=itemgetter('tick')):
        values = {}
        for row in group:
            key = (row['entity_id'], row['class_id'], row['serial']), tuple(row['field_path'])
            typed = row['schema_type'], row['value']
            if key in values:
                io.require(values[key] == typed, f'Sequential/checkpoint resident values disagree at {tick}: {key}')
                counters['duplicate_rows'] += 1
            values[key] = typed
        yield tick, values


def validate_base(tick, guards, ownership, resets, writes, values, pawn_wires, counters, *, empty_scalar_pair=False):
    io.require(set(values) == set(base_keys(guards, ownership, resets)), f'Incomplete base audit at {tick}')
    for key, expected in guards.items():
        _, raw = values[key]
        actual = raw if expected == ABSENT else scalar(raw)
        io.require(actual == expected, f'Base timing or source active handle differs at {tick}: {key}, {actual}')
    for target, (pawn, paths) in ownership.items():
        observed = {values[target, path][1] for path in paths}
        io.require(f'U32({pawn})' in observed, f'Target ownership mismatch at {tick}: {target}, {observed}')
    for target, (requesters, fields, paths) in resets.items():
        raw_owners = {values[target, path][1] for path in paths}
        owners = {scalar(raw) for raw in raw_owners if raw != ABSENT}
        live = owners.intersection(pawn_wires)
        io.require(live or owners == {0xffffff}, f'Unknown reset ownership at {tick}: {target}, {raw_owners}')
        keys = [(target, path) for path in fields]
        pending = [key in writes for key in keys]
        io.require(all(pending) or not any(pending), 'Partial source scalar override')
        disposition = reset_disposition(requesters, live, source_override=all(pending))
        counters[disposition] += 1
        if disposition == 'restore_base':
            if empty_scalar_pair and all(values[key][1] == ABSENT for key in keys):
                # The first-party receiver adds both fields to the old schema without values.
                # Clear an earlier authored pair when its timing interval ends.
                writes[keys[0]] = 'u32', 0
                writes[keys[1]] = 'f32', 0.0
                counters['cleared_unset_scalar_pair'] += 1
                continue
            for key, kind in zip(keys, ('u32', 'f32'), strict=True):
                _, raw = values[key]
                io.require(raw != ABSENT, f'Absent base scalar at reset {tick}: {key}')
                value = scalar(raw)
                writes[key] = kind, f32(value) if kind == 'f32' else value


def expectations(timing, writes, vectors):
    values = dict(writes)
    for raw_identity, data, previous_length in vectors:
        identity = tuple(raw_identity)
        values[identity, timing] = 'u32', len(data)
        for i, byte in enumerate(data):
            values[identity, (*timing, i)] = 'u32', byte
        for i in range(len(data), previous_length):
            values[identity, (*timing, i)] = 'absent', ABSENT
    return values


def schedule_row(tick, key, typed):
    (entity, cls, serial), path = key
    kind, value = typed
    return dict(tick=tick, entity_index=entity, class_id=cls, serial=serial,
                field_path=path, value=dict(type=kind, value=value))


def check_envelope(base, output, first_allowed, *, ordinary_ticks=None, scheduled_frames=None):
    """Require identical metadata, frame order, and all non-entity messages."""
    changed, count = 0, 0
    seen = set()
    remaining = None if scheduled_frames is None else dict(scheduled_frames)
    with (Path(base).open('rb') as a, Path(output).open('rb') as b,
          mmap.mmap(a.fileno(), 0, access=mmap.ACCESS_READ) as before,
          mmap.mmap(b.fileno(), 0, access=mmap.ACCESS_READ) as after):
        for left, right in zip(wire.frames(before), wire.frames(after), strict=True):
            kind, tick = left[1] & ~64, left[2]
            io.require((kind, tick) == (right[1] & ~64, right[2]), 'Frame layout changed')
            ordinal = count
            count += 1
            if left[4] == right[4]:
                continue
            if remaining is not None:
                io.require(remaining.pop(ordinal, None) == (kind, tick),
                           f'Changed frame outside the physical write schedule at {ordinal}')
            if ordinary_ticks is not None:
                io.require(kind == 7 and tick in ordinary_ticks and tick not in seen,
                           f'Changed packet outside the unique ordinary write schedule at {tick}')
                seen.add(tick)
            io.require(kind in (7, 13) and tick >= first_allowed, f'Unexpected changed frame at {tick}')
            a_packet, b_packet = payload(left), payload(right)
            if kind == 13:
                io.require([raw for tag, _, _, raw in wire.fields(a_packet) if tag != 2] ==
                           [raw for tag, _, _, raw in wire.fields(b_packet) if tag != 2],
                           f'Checkpoint metadata changed at {tick}')
                a_packet, b_packet = one_field(a_packet, 2), one_field(b_packet, 2)
            io.require([raw for tag, _, _, raw in wire.fields(a_packet) if tag != 3] ==
                       [raw for tag, _, _, raw in wire.fields(b_packet) if tag != 3],
                       f'Outer packet fields changed at {tick}')
            for x, y in zip(wire.messages(one_field(a_packet, 3)), wire.messages(one_field(b_packet, 3)), strict=True):
                io.require(x[0] == y[0] and (x[0] == 55 or x[1] == y[1]), f'Unrelated network message changed at {tick}')
                if x[0] == 55:
                    io.require([raw for tag, _, _, raw in wire.fields(x[1]) if tag not in (2, 7, 13)] ==
                               [raw for tag, _, _, raw in wire.fields(y[1]) if tag not in (2, 7, 13)],
                               f'Unrelated entity envelope field changed at {tick}')
            changed += 1
    io.require(not remaining, 'Physical write schedule has unchanged frames')
    return changed, count


def retire(path, root):
    path = io.ordinary_path(path, (root,))
    subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                    'Remove-Item -LiteralPath $env:UPGRADER_TIMING_TEMP -ErrorAction Stop'],
                   env={**os.environ, 'UPGRADER_TIMING_TEMP': str(path)}, check=True, capture_output=True)


def apply_timeline(out, *, trace_pin, trace, signals, base, writer, resident_auditor, schema_reader,
                   external_receipt, tools, classes, pawn_class, timing_path, lifetimes, empty_scalar_pair=False):
    ticks, checkpoints = signals['observed_ticks'], set(signals['checkpoints'])
    full_opening = 0 in checkpoints
    io.require(ticks and ticks[0] > 0 and (full_opening or ticks[0] == 1), 'Unexpected timing origin')
    actors = load_actors(trace, pawn_class)
    timing = tuple(timing_path)
    active = tuple(serializer_paths(schema_reader['path'], base['path'], 'CCSPlayerPawn',
                                    ('m_hActiveWeapon',))['m_hActiveWeapon'])
    weapons = weapon_paths(base['path'], schema_reader['path'], classes, signals['weapon_generations'])
    pawn_wires = {pawn for _, pawn, _, _ in actors}
    counters = Counter()
    out.mkdir()
    base_query, output_query, expected_file, schedule = (out/name for name in
        ('base-queries.jsonl', 'output-queries.jsonl', 'expectations.jsonl', 'schedule.json'))

    def plan():
        return plans(actors, ticks, checkpoints, timing, active, weapons, lifetimes)

    def audit(demo, queries, label):
        return run([resident_auditor['path'], str(demo), str(queries)], out/f'{label}-audit.log',
                   timeout=1200, decode=read_json_lines)

    with base_query.open('x', encoding='utf-8') as query:
        write_query_groups(query, (row for tick, guards, owners, resets, _, _, _ in plan()
                                   for row in query_rows(tick, base_keys(guards, owners, resets))))
    print('Base query prepared', base_query.stat().st_size, flush=True)

    with (closing(audit(base['path'], base_query, 'base')) as rows,
          output_query.open('x', encoding='utf-8') as queries, expected_file.open('x', encoding='utf-8') as expected,
          schedule.open('x', encoding='utf-8', newline='\n') as write_file):
        write_file.write('{"writes":[\n')
        audit_iter = iter(grouped_audit(rows, counters))
        for proposal in plan():
            tick, guards, owners, resets, writes, vectors, built = proposal
            if any(base_keys(guards, owners, resets)):
                observed_tick, values = next(audit_iter)
                io.require(tick == observed_tick, f'Base audit skipped tick {tick}')
            else:
                values = {}
            validate_base(tick, guards, owners, resets, writes, values, pawn_wires, counters,
                          empty_scalar_pair=empty_scalar_pair)
            for key, typed in writes.items():
                if counters['writes']:
                    write_file.write(',\n')
                write_file.write(compact(schedule_row(tick, key, typed)))
                counters['writes'] += 1
            # Vectors cover their own writes, so only non-vector changes go into the expectation spool.
            changes = [[identity, path, kind, value] for (identity, path), (kind, value) in writes.items()
                       if path[:len(timing)] != timing or identity[1] != pawn_class]
            desired = expectations(timing, writes, vectors)
            if desired:
                expected.write(compact(dict(tick=tick, changes=changes,
                    vectors=[[identity, data.hex(), length] for identity, data, length in vectors]))+'\n')
                write_query_groups(queries, query_rows(tick, desired))
            counters['root_guards'] += len(guards) // 2
            counters['owner_guards'] += len(owners)
            counters['built'] += built
            counters['vectors'] += len(vectors)
            counters['fields'] += len(desired)
            if tick % 16384 == 0:
                io.require(write_file.tell() <= MAX_SCHEDULE, 'Timing schedule exceeds configured extent')
                print(f'Planned through {tick:,}', flush=True)
        io.require(next(audit_iter, None) is None, 'Unconsumed base audit rows')
        write_file.write('\n]}\n')

    expected_root_guards = sum(
        sum(1 for t in ticks if actor.get('first_tick', actor['spans'][0]['start']) <= t <= actor.get('last_tick', actor['spans'][-1]['end']))
        for _, _, actor, _ in actors
    )
    io.require(counters['root_guards'] == expected_root_guards and counters['writes'] > 0,
               'Missing whole-timeline source guards or writes')
    schedule_pin = pin_large_file(schedule, MAX_SCHEDULE)
    retire(base_query, out)
    print(f'Applying {counters["writes"]:,} scheduled fields', flush=True)
    output = out/'pilot.dem'
    done = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                           base['path'], str(schedule), str(output)], capture_output=True, text=True, timeout=600)
    io.require(done.returncode == 0, 'Timeline application failed: '+done.stderr[-4000:])
    (out/'writer.log').write_text(done.stdout, encoding='utf-8')
    print('Auditing written fields and complete resident vectors', flush=True)
    with closing(audit(output, output_query, 'output')) as rows, expected_file.open('rb') as expected:
        for planned, (tick, values) in zip(read_json_lines(expected), grouped_audit(rows, counters), strict=True):
            io.require(planned['tick'] == tick, f'Output audit skipped tick {planned["tick"]}')
            wanted = expectations(timing, { (tuple(e), tuple(p)):(k,v) for e,p,k,v in planned['changes'] },
                                  [(e, bytes.fromhex(data), length) for e,data,length in planned['vectors']])
            io.require(set(wanted) == set(values), f'Incomplete output audit at {tick}')
            for key, (kind, target) in wanted.items():
                _, raw = values[key]
                actual = raw if kind == 'absent' else (f32(scalar(raw)) if kind == 'f32' else scalar(raw))
                io.require(actual == target, f'Output resident field differs at {tick}: {key}, {actual} vs {target}')
            counters['verified'] += len(wanted)
            if tick % 32768 == 0 and tick:
                print(f'Verified through {tick:,}', flush=True)
    io.require(counters['verified'] == counters['fields'], 'Incomplete resident output audit')
    changed, frame_count = check_envelope(base['path'], output, ticks[0] if full_opening else 0)
    events = source_weapon_events.read_events(Path(base['path']))
    io.require(source_weapon_events.read_events(output) == events, 'Original events changed')
    tools.check_unchanged()
    for ref in (writer, resident_auditor, schema_reader, trace_pin, external_receipt):
        io.require(io.pin(ref['path']) == ref, 'Pinned tool or receipt changed')
    for ref in (base, trace['source']):
        io.require(pin_demo(ref['path']) == ref, 'Pinned demo changed')
    io.require(pin_large_file(schedule, MAX_SCHEDULE) == schedule_pin, 'Schedule changed during replay')
    output_pin = pin_demo(output)
    for path in (output_query, expected_file, schedule):
        retire(path, out)
    report = dict(schema='source-built-timing-timeline-pilot.v1', producer=io.pin(__file__), trace=trace_pin,
        source=trace['source'], base=base, output=output_pin, writer=writer, resident_auditor=resident_auditor,
        schema_reader=schema_reader, external_base_receipt=external_receipt, schedule=schedule_pin,
        schedule_retired=True, actors=len(actors), observed_built_actor_ticks=counters['built'],
        logical_counts=trace['counts'], gap_reasons=trace['gap_reasons'], base_absent_vector_checks=counters['root_guards'],
        source_active_checks=counters['root_guards'], base_active_ownership_checks=counters['owner_guards'],
        complete_observed_vectors_verified=counters['vectors']-(sum(1 for _,_,actor,_ in actors if actor.get('first_tick',actor['spans'][0]['start'])==1) if not full_opening else 0),
        scheduled_fields_verified=counters['writes'], resident_written_fields_verified=counters['writes'],
        complete_audit_fields_verified=counters['verified'], identical_sequential_checkpoint_rows_verified=counters['duplicate_rows'],
        scalar_reset_ownership_outcomes={k:counters[k] for k in
            ('restore_base','skip_transferred_owner','keep_source_constructed_fields','cleared_unset_scalar_pair')},
        changed_packet_count=changed, frame_count=frame_count, original_events_unchanged=True,
        original_event_count=len(events), tick_zero_policy='preserve' if full_opening else 'clip_seed',
        audit_batches=2, temporary_raw_exports_retired=True, frames_saved=0, body_recipes_changed=False,
        models_changed=False, native_qualified=False, conversion_qualified=False, promoted=False)
    (out/'pilot.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(compact({k:report[k] for k in ('output','observed_built_actor_ticks','resident_written_fields_verified',
                                        'original_event_count','tick_zero_policy')}))
