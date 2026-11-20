"""Apply a source-built, gap-free opening to an isolated native diagnostic.

This is not a whole-match converter. A checked reset ends the diagnostic:
scalar values return to the base and an absent base vector becomes explicit
empty. Body recipes, models, source gameplay and events are not edited.
"""
import argparse
import bisect
import json
import mmap
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import scalar, path_map
from .external_cs2_upgrader_v1 import wire, source_weapon_events
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .build_viewmodel_draw_timing_v1 import f32
from .timing_signal_deltas_v1 import expand_signals
from .build_legacy_timing_trace_v1 import trace_producer_matches


def expanded_prefix(actor, through):
    io.require(type(through) is int and 2 <= through <= 1024, 'Bounded opening required')
    io.require(any(s['start'] == 1 and s['end'] >= through and
        s['status'] == 'built_pending_native' for s in actor['spans']),
        'One uninterrupted source-built opening required; gaps are never filled')
    records = actor['recipes']; ticks = [r['tick'] for r in records]
    io.require(ticks and ticks[0] == 1 and ticks == sorted(set(ticks)), 'Ordered opening records required')
    return [dict(records[bisect.bisect_right(ticks, t)-1], tick=t) for t in range(1, through+1)]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--trace', type=Path, required=True)
    p.add_argument('--pawn', type=int, required=True)
    p.add_argument('--through-tick', type=int, required=True)
    p.add_argument('--writer', type=Path, required=True)
    p.add_argument('--writer-sha256', required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args(argv); fresh_directory(a.out)
    trace_ref, trace = io.document(a.trace)
    io.require(trace['schema'] == 'legacy-built-timing-trace.v1' and trace_producer_matches(trace['producer'])
        and not trace.get('legacy_ssg08_bindings'), 'Recognized opening trace without a target-bound graph required')
    for ref in trace['clock_sources']:
        io.require(io.pin(ref['path']) == ref, 'Trace clock source changed')
    signals_ref, signals = io.document(trace['signals']['path'])
    io.require(signals_ref == trace['signals'] and signals['source'] == trace['source'] and
        pin_demo(trace['source']['path']) == trace['source'], 'Original signal/source binding differs')
    _, intents = io.document(signals['intents']['path'])
    io.require(io.pin(signals['intents']['path']) == signals['intents'], 'Source intents changed')
    base = intents['candidate']; io.require(pin_demo(base['path']) == base, 'Base candidate changed')
    entry = [e for e in trace['actors'] if e['actor']['pawn'] == a.pawn]
    io.require(len(entry) == 1, 'One source pawn generation required'); entry = entry[0]
    actor_ref, actor = io.document(entry['trace']['path'])
    io.require(actor_ref == entry['trace'], 'Actor trace changed')
    steps = expanded_prefix(actor, a.through_tick); end = a.through_tick+1
    io.require(set(range(1, end+2)) <= set(signals['observed_ticks']), 'Every diagnostic/reset tick needs a source packet')
    sig_ref, sig = io.document(actor['source_signals']['path'])
    io.require(sig_ref == actor['source_signals'], 'Actor source signals changed')
    observations = {s['tick']: s for s in expand_signals(sig['changes'], signals['observed_ticks'])}
    for s in steps:
        old = observations[s['tick']]
        io.require(old['handle'] == s['handle'] and old['pawn']['m_iHealth'] > 0 and
            old['pawn']['m_lifeState'] == 0, 'Source active/alive binding changed')
    writer = io.pin(a.writer)
    io.require(writer['sha256'] == a.writer_sha256.upper(), 'Reviewed exact writer required')
    tools = Toolset(); classes, _ = class_and_packet_index(base['path'])
    pc, timing = timing_field(base['path']); pawn = actor['actor']; ps = pawn['pawn_wire'] >> 14
    generations = signals['weapon_generations']; handles = sorted({s['handle'] for s in steps} |
        {s['outgoing_handle'] for s in steps if s['outgoing_handle'] is not None})
    a.out.mkdir(); query_path = a.out/'audit-query.json'

    def query(t, entity, cls, serial, paths):
        return dict(tick=t, entity_id=entity, class_id=cls, serial=serial, field_paths=paths)

    def audit(demo, queries):
        result = []
        for start in range(0, len(queries), 128):
            query_path.write_text(json.dumps(dict(queries=queries[start:start+128])))
            raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), str(demo), str(query_path)], timeout=120)
            io.require(len(raw) <= 2*1024**2, 'Bounded resident-field audit required')
            result.extend(json.loads(raw))
        return result

    discovery = audit(base['path'], [query(2, a.pawn, pc, ps, [])])
    active_path = path_map(discovery, ('m_hActiveWeapon',))['m_hActiveWeapon']
    weapon_paths = {}; identities = {}
    wanted = ('m_iWeaponGameplayAnimState', 'm_flWeaponGameplayAnimStateTimestamp', 'm_hOwnerEntity', 'm_hParent')
    for h in handles:
        g = generations[str(h)]; identity = (g['entity'], classes[g['class_name']], g['serial'])
        io.require(h == g['entity'] | (g['serial'] << 14), 'Full source weapon handle required')
        first = next(s['tick'] for s in steps if h in (s['handle'], s['outgoing_handle']))
        rows = audit(base['path'], [query(first, *identity, [])])
        paths = path_map(rows, wanted)
        io.require(set(wanted[:2]) <= set(paths) and any(k in paths for k in wanted[2:]), 'Target weapon schema incomplete')
        identities[h], weapon_paths[h] = identity, paths
    guards = []
    for s in steps:
        guards.append(query(s['tick'], a.pawn, pc, ps, [active_path]))
        h = s['handle']; paths = weapon_paths[h]
        guards.append(query(s['tick'], *identities[h], [paths[k] for k in wanted[2:] if k in paths]))
    guarded = audit(base['path'], guards)
    by_tick = {}
    for row in guarded: by_tick.setdefault(row['tick'], []).append(row)
    for s in steps:
        rows = by_tick[s['tick']]
        active = [r for r in rows if r['entity_id'] == a.pawn]
        io.require(len(active) == 1 and scalar(active[0]['value']) == s['handle'], 'Target active handle differs from source')
        owned = [scalar(r['value']) for r in rows if r['entity_id'] == identities[s['handle']][0]]
        io.require(pawn['pawn_wire'] in owned, 'Target weapon is not owned by source pawn')
    # Read the exact scalar reset state. The base has no timing vector in the
    # usual legacy case; explicitly empty is the diagnostic reset, not a claim
    # of restoring the absence of a transmitted field.
    reset_queries = [query(end, a.pawn, pc, ps, [timing])]
    reset_queries += [query(end, *identities[h], [weapon_paths[h][k] for k in wanted[:2]]) for h in handles]
    reset_rows = audit(base['path'], reset_queries)
    vector_row = next(r for r in reset_rows if r['entity_id'] == a.pawn)
    length = 0 if vector_row['value'] == '<absent/default>' else scalar(vector_row['value'])
    io.require(type(length) is int and 0 <= length <= 256, 'Bounded base reset vector required')
    reset_vector = b''
    if length:
        rr = audit(base['path'], [query(end, a.pawn, pc, ps, [timing+[i] for i in range(length)])])
        reset_vector = bytes(scalar(r['value']) for r in sorted(rr, key=lambda r:r['field_path']))
    writes = []; expected = {}; changed_paths = {}

    def write(t, identity, path, kind, value):
        key = (t, *identity, tuple(path)); io.require(key not in expected, 'Duplicate planned field')
        expected[key] = value
        writes.append(dict(tick=t, entity_index=identity[0], class_id=identity[1], serial=identity[2],
            field_path=path, value=dict(type=kind, value=value)))
        changed_paths.setdefault(identity, set()).add(tuple(path))

    def vector(t, payload):
        write(t, (a.pawn, pc, ps), timing, 'u32', len(payload))
        for i, byte in enumerate(payload): write(t, (a.pawn, pc, ps), timing+[i], 'u32', byte)

    for s in [dict(steps[0], tick=0)]+steps:
        t = s['tick']; vector(t, bytes.fromhex(s['hex']))
        for h, state in [(s['handle'], s['state'])]+([(s['outgoing_handle'], s['outgoing_state'])] if s['outgoing_handle'] is not None else []):
            paths = weapon_paths[h]
            write(t, identities[h], paths[wanted[0]], 'u32', state)
            write(t, identities[h], paths[wanted[1]], 'f32', f32(s['timestamp']))
    vector(end, reset_vector)
    for row in reset_rows:
        if row['entity_id'] == a.pawn: continue
        value = scalar(row['value']); kind = 'f32' if row['schema_type'] == 'GameTime_t' else 'u32'
        write(end, (row['entity_id'], row['class_id'], row['serial']), row['field_path'], kind, f32(value) if kind == 'f32' else value)
    schedule = a.out/'schedule.json'; schedule.write_text(json.dumps(dict(writes=writes), separators=(',', ':'))+'\n')
    output = a.out/'pilot.dem'
    done = subprocess.run([str(a.writer), '--replace-existing-delta-writes', '--allow-create-writes',
        base['path'], str(schedule), str(output)], capture_output=True, text=True, timeout=180)
    io.require(done.returncode == 0, 'Exact field application failed: '+done.stderr[-2000:])
    checks = {}
    for key, value in expected.items():
        t, e, c, n, path = key; checks.setdefault((t,e,c,n), []).append(list(path))
    verified = audit(output, [query(t,e,c,n,paths) for (t,e,c,n),paths in checks.items()])
    io.require(len(verified) == len(expected), 'Every scheduled field must be read back')
    for r in verified:
        key = (r['tick'], r['entity_id'], r['class_id'], r['serial'], tuple(r['field_path']))
        actual = scalar(r['value']); target = expected[key]
        if type(target) is float: actual = f32(actual)
        io.require(actual == target, 'Resident field differs from planned source timing: '+str(key))
    reductions = []
    previous_length = 0
    for s in steps+[dict(tick=end, hex=reset_vector.hex())]:
        size = len(bytes.fromhex(s['hex']))
        if size < previous_length:
            reductions.append(query(s['tick'], a.pawn, pc, ps,
                [timing+[i] for i in range(size, previous_length)]))
        previous_length = size
    pruned = audit(output, reductions)
    io.require(all(r['value'] == '<absent/default>' for r in pruned), 'A shortened vector retained stale descendants')
    events = source_weapon_events.read_events(Path(base['path']))
    io.require(source_weapon_events.read_events(output) == events, 'Original events changed')
    changed = []
    with Path(base['path']).open('rb') as b, output.open('rb') as o, mmap.mmap(b.fileno(),0,access=mmap.ACCESS_READ) as bm, mmap.mmap(o.fileno(),0,access=mmap.ACCESS_READ) as om:
        before, after = list(wire.frames(bm)), list(wire.frames(om))
        io.require(len(before) == len(after), 'Frame count changed')
        for old, new in zip(before, after):
            io.require((old[1]&~64, old[2]) == (new[1]&~64, new[2]), 'Packet order/clock changed')
            if old[4] != new[4]:
                io.require(old[1]&~64 in (7,13) and 0 <= old[2] <= end, 'Frame outside bounded pilot changed')
                changed.append(dict(command=old[1], tick=old[2]))
    tools.check_unchanged()
    io.require(io.pin(a.writer) == writer and pin_demo(base['path']) == base and
        pin_demo(trace['source']['path']) == trace['source'], 'Inputs changed during diagnostic')
    result = dict(schema='source-built-timing-prefix-pilot.v1', producer=io.pin(__file__), trace=trace_ref,
        actor_trace=actor_ref, source=trace['source'], base=base, output=pin_demo(output), actor=pawn,
        window=[1,a.through_tick], reset_tick=end, source_packet_gaps_in_window=0,
        active_and_owner_snapshots_verified=len(steps), resident_fields_verified=len(expected),
        pruned_vector_descendants_verified=len(pruned),
        changed_frames=changed, original_events_unchanged=True, original_event_count=len(events),
        reset_vector_base_absent=vector_row['value']=='<absent/default>', reset_vector_bytes=length,
        reset_policy='Restore exact base scalar values and vector bytes; absent base vector becomes explicit empty.',
        schedule=io.pin(schedule), writer=writer, toolset=tools.receipt(),
        body_recipes_changed=False, models_changed=False, native_qualified=False,
        usable_whole_match=False, conversion_qualified=False, promoted=False)
    (a.out/'pilot.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('output','window','reset_tick','resident_fields_verified','original_event_count')}))


if __name__ == '__main__': main()
