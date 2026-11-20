"""Apply a witnessed round respawn and exact rejoin to the complete timing candidate."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import apply_timeline
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import Lifetimes, timeline
from .build_legacy_timing_trace_v1 import append_span
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .timing_signal_deltas_v1 import expand_signals


RECIPE_FIELDS = ('tick', 'handle', 'state', 'timestamp', 'hex', 'outgoing_state', 'outgoing_handle')


def checked(ref):
    actual, data = document(ref['path'])
    io.require(actual == ref, 'Pinned timing input changed: '+ref['path'])
    return data


def merge_actor(actor, signals, proof):
    old = proof['original_lifetimes']['removed']
    start = proof['knife_rows'][0]['tick']
    rejoin = proof['rows'][-1]['tick']
    observed = signals['observed_ticks']
    window = [t for t in observed if start <= t < rejoin]
    edits = proof['knife_rows'] + proof['rows'][:-1]
    io.require([r['tick'] for r in edits] == window and rejoin in observed and
               old['last_live_tick'] + 1 == proof['rows'][0]['tick'] and
               all(r['outgoing_handle'] is None for r in edits[:-1]),
               'Dense observed repair and a single ordinary outgoing write required')
    prior = list(timeline(actor, [*window, rejoin]))
    io.require(all(prior[-1][k] == proof['rows'][-1][k] for k in RECIPE_FIELDS),
               'Rejoin must reproduce the complete original candidate row')
    source = checked(actor['source_signals'])
    before, old_handle = old['last_live_tick'], proof['knife_rows'][-1]['handle']
    io.require(window[-1] == rejoin-1 and before == proof['knife_rows'][-1]['tick'],
               'The knife and Glock edges must each be observed')
    for current, proposed in zip((r for r in expand_signals(source['changes'], observed)
                                  if start <= r['tick'] < rejoin), edits, strict=True):
        io.require(current['tick'] == proposed['tick'] and current['handle'] == proposed['handle'] and
                   current['pawn']['m_lifeState'] == 0 and current['pawn']['m_iHealth'] > 0 and
                   (current['handle'] != old_handle or current['tick'] <= before) and
                   proposed['outgoing_handle'] != old_handle, 'Proposed publication disagrees with source lifetime')
    records = [r for r in actor['recipes'] if r['tick'] < start]
    records.extend(dict({k: r[k] for k in RECIPE_FIELDS},
                        checkpoint=r['tick'] in signals['checkpoints']) for r in edits)
    if not any(r['tick'] == rejoin for r in actor['recipes']):
        records.append(dict({k: prior[-1][k] for k in RECIPE_FIELDS}, checkpoint=False))
    records.extend(r for r in actor['recipes'] if r['tick'] >= rejoin)
    spans = []
    recovered = Counter()
    for span in actor['spans']:
        a, b = span['start'], span['end']
        for low, high, replaced in ((a, min(b,start-1),False), (max(a,start),min(b,rejoin-1),True),
                                    (max(a,rejoin),b,False)):
            if low > high:
                continue
            if replaced and span['status'] != 'built_pending_native':
                io.require(span['status'] == 'gap', 'A repair cannot replace a dead interval')
                recovered[span['reason']] += high-low+1
            status, reason = ('built_pending_native',None) if replaced else (span['status'],span['reason'])
            append_span(spans, low, status, reason)
            spans[-1]['end'] = high
    counts = Counter(actor['counts'])
    counts['gap'] -= sum(recovered.values())
    counts['built_pending_native'] += sum(recovered.values())
    patched = dict(actor, recipes=records, spans=spans, counts=dict(counts), qualified_for_demo_grafting=False)
    patched.pop('recipe_digest')
    patched['schema'] = 'round-respawn-actor-timing-candidate.2000948.v1'
    merged = list(timeline(patched, [*window, rejoin]))
    io.require(all(all(a[k]==b[k] for k in RECIPE_FIELDS) for a,b in zip(merged, edits+[prior[-1]], strict=True)),
               'Repaired trace must reproduce the proposed vectors and exact rejoin')
    return patched, recovered, window


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('parent', 'rejoin-proof', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    inputs = fresh_directory(args.out.with_name(args.out.name+'-inputs'))
    parent_ref, parent = document(args.parent)
    proof_ref, proof = document(args.rejoin_proof)
    trace = checked(parent['trace'])
    signals = checked(trace['signals'])
    control = checked(proof['native_control'])
    io.require(parent['schema'] == 'source-built-timing-timeline-pilot.v1' and parent['original_events_unchanged'] and
               proof['schema'] == 'older-bayonet-glock-round-respawn-rejoin.2000948.v1' and
               proof['source'] == parent['source'] == signals['source'] and proof['trace'] == parent['trace'] and
               control['schema'] == 'bayonet-glock-round-respawn.2000948.v1' and control['exact_rows'] == 63 and
               control['resource_bank']['environment'] == trace['resource_bank']['environment'] and
               all(pin_demo(parent[k]['path']) == parent[k] for k in ('base','source','output')),
               'Exact parent timing and current respawn evidence required')
    entry, = [e for e in trace['actors'] if e['actor'] == proof['pawn']]
    patched, recovered, window = merge_actor(checked(entry['trace']), signals, proof)
    inputs.mkdir()
    actor_ref = dump(inputs/'actor.json', patched)
    gained = sum(recovered.values())
    counts = Counter(trace['counts'])
    counts['gap'] -= gained
    counts['built_pending_native'] += gained
    reasons = dict(Counter(trace['gap_reasons']) - recovered)
    variant = dict(trace, schema='round-respawn-timing-candidate.2000948.v1', producer=io.pin(__file__),
                   actors=[dict(e, trace=actor_ref, counts=patched['counts'], recipe_records=len(patched['recipes']))
                           if e == entry else e for e in trace['actors']],
                   counts=dict(counts), gap_reasons=reasons, full_coverage=counts['gap']==0,
                   parent=parent_ref, rejoin_proof=proof_ref, native_qualified=False, conversion_qualified=False)
    variant_ref = dump(inputs/'trace.json', variant)
    base = parent['base']
    tools = Toolset()
    classes, _ = class_and_packet_index(base['path'])
    pawn_class, timing = timing_field(base['path'])
    lifetimes = Lifetimes(json.loads(subprocess.check_output(
        [str(tools.tool('inspect-entity-events')), base['path']], timeout=120)))
    pins = {k: parent[k] for k in ('writer','resident_auditor','schema_reader')}
    io.require(all(io.pin(ref['path']) == ref for ref in pins.values()), 'Pinned timeline tools changed')
    print('Prepared', len(window), 'source-confirmed observed rows and exact rejoin', flush=True)
    apply_timeline(args.out, trace_pin=variant_ref, trace=variant, signals=signals, base=base, **pins,
                   external_receipt=parent['external_base_receipt'], tools=tools, classes=classes,
                   pawn_class=pawn_class, timing_path=timing, lifetimes=lifetimes)
    new_ref, new = document(args.out/'pilot.json')
    io.require(new['original_event_count'] == parent['original_event_count'] and new['frame_count'] == parent['frame_count'],
               'Round respawn must preserve the match envelope and every event')
    print(new_ref)


if __name__ == '__main__':
    main()
