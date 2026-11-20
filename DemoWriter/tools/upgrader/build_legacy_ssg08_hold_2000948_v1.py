"""Rebuild one source-confirmed legacy SSG 08 hold for paired native playback."""

import argparse
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import apply_timeline
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import Lifetimes
from .compare_ssg08_graph_variants_2000948_v1 import legacy_root
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .prove_ssg08_scope_return_2000948_v1 import WEAPON, stock_root
from .scope_input_timing_v1 import calibrated_scope_profile, scope_change
from .source_gameplay_timestamp_v1 import state_timestamp
from .ssg08_timing_clock_v1 import StockSSG08TimingClock
from .timing_signal_deltas_v1 import SignalDeltas, expand_signals


def checked(ref):
    actual, value = document(ref['path'])
    io.require(actual == ref, 'Input changed: ' + ref['path'])
    return value


def hold_recipe(signals, source, hold, actions, bank, branch, root, scope):
    start, end, handle = hold['start'], hold['end'], hold['handle']
    key = hold['pawn_wire']
    rows = [r for r in expand_signals(source['changes'], signals['observed_ticks'])
            if start - 1 <= r['tick'] <= end]
    io.require([r['tick'] for r in rows] == list(range(start - 1, end + 1)) and rows[0]['handle'] != handle,
               'Complete source observations and a genuine incoming handle change required')
    graph = bank.get(branch['graph_resource'])
    clips = {name: bank.get(name) for name in graph['m_resources'] if name.endswith('.vnmclip')}
    interval = signals['interval']
    clock = StockSSG08TimingClock(root, graph, clips, WEAPON, first_tick=start, interval=interval,
        action_scale=1, seed='draw', empty_overlay_tracks=True, initial_ammo=rows[1]['weapon']['m_iClip1'])
    delta, records = SignalDeltas(), []
    stamps, witnesses = {}, []
    state, stamp = None, None
    for prev, row in zip(rows[:-1], rows[1:], strict=True):
        tick, pawn, weapon = row['tick'], row['pawn'], row['weapon']
        io.require(row['handle'] == handle and pawn['m_lifeState'] == 0 and 0 < pawn['m_iHealth'] <= 100 and
                   weapon['m_iItemDefinitionIndex'] == 40 and key in (weapon['m_hOwnerEntity'], weapon['m_hParent']) and
                   weapon['m_bInReload'] is False and not pawn['m_bIsLookingAtWeapon'] and
                   not pawn['m_bIsHoldingLookAtWeapon'], 'Unqualified SSG 08 hold state at ' + str(tick))
        event = actions.get(tick)
        action = 'fire' if event == 'weapon_fire' else None
        zoom = tick > start and scope_change(prev['weapon'], weapon, prev['pawn'], pawn, action=action)
        io.require(zoom == (event == 'weapon_zoom') and (tick != start or not pawn['m_bIsScoped']),
                   'Recorded scope edge differs from typed source state at ' + str(tick))
        interrupted = zoom and clock.phase == 'fire' and tick <= clock.fire_end
        value = clock.advance(tick, action=action, ammo_after_shot=weapon['m_iClip1'] if action else None,
                              scope_interrupt=interrupted)
        if tick == start or action or zoom or state != value['gameplay_state']:
            state = value['gameplay_state']
            stamp = state_timestamp('gun', 'scope' if zoom else action, server_tick=signals['origin'] + tick,
                interval=interval, fields=weapon, deploy=tick == start, action_data=scope)
        if event is not None:
            witnesses.append(dict(tick=tick, event=event, zoomed=pawn['m_bIsScoped'],
                                  interrupted=interrupted, state=state, timestamp=stamp))
        if tick > start:
            delta.observe(tick, handle, pawn, weapon)
        if start < tick < end:
            stamps[tick] = (state, stamp, value['phase'], pawn)
            records.append(dict(tick=tick, handle=handle, state=state, timestamp=stamp,
                hex=value['payload'].hex(), outgoing_handle=None, outgoing_state=None))
    return delta.records, records, stamps, witnesses


def native_points(plan, hold, operand, stamps, witnesses):
    start, end, handle = hold['start'], hold['end'], hold['handle']
    actor, = [r for r in plan['roster'] if r['pawn_wire_handle'] == hold['pawn_wire']]
    label_roles = {start + 41: 'draw'}
    label_roles.update({r['tick'] + 1: r['event'] for r in witnesses})
    io.require(len(label_roles) == len(witnesses) + 1 and set(label_roles) <= stamps.keys() and
               not set(label_roles).intersection(r['tick'] for r in plan['points']),
               'Exact independent labels must be distinct and inside the reconstructed hold')
    points, prediction = [], []
    for tick, role in sorted(label_roles.items()):
        state, timestamp, phase, pawn = stamps[tick]
        snapshot = {k: pawn[k] for k in ('m_iHealth', 'm_lifeState', 'm_hActiveWeapon')}
        io.require(snapshot['m_hActiveWeapon'] == handle, 'Exact source probe handle required')
        points.append(dict(pawn=actor['pawn'], player=actor['player'], pawn_wire_handle=actor['pawn_wire_handle'],
            tick=tick, start=start, end=end, handle=handle, weapon_class=hold['weapon_generation']['class_name'],
            subclass=operand['m_nSubclassID'], source_snapshot=snapshot, candidate_snapshot=snapshot))
        prediction.append(dict(tick=tick, role=role, phase=phase, state=state, timestamp=timestamp,
                               source_scoped=pawn['m_bIsScoped']))
    return points, prediction


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('proven-plan', 'clock-proof', 'census', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    for name in ('pawn', 'start'):
        parser.add_argument('--' + name, type=int, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    support = fresh_directory(args.out.with_name(args.out.name + '-inputs'))
    plan_ref, plan = document(args.proven_plan)
    proof_ref, proof = document(args.clock_proof)
    census_ref, census = document(args.census)
    authority = checked(census['native_clock_response'])
    control = checked(authority['control'])
    parent = checked(plan['ssg08_timing_probe'])
    parent_trace = checked(parent['trace'])
    previous_actor, = parent_trace['actors']
    previous_recipes = checked(previous_actor['trace'])['recipes']
    original = checked(census['trace'])
    signals = checked(census['signals'])
    intents = checked(census['intents'])
    operand_docs = [checked(census[name]) for name in ('source_operand_reads', 'converted_operand_reads')]
    io.require(plan['candidate'] == parent['output'] and control['legacy_build'] == plan['ssg08_timing_probe'] and
               authority['results']['legacy-child']['position_response_labels'] and
               proof_ref == parent_trace['proof'] and proof['exact_after_key_remap'] and
               original['signals'] == census['signals'] and signals['intents'] == census['intents'] and
               parent['source'] == original['source'] and plan['source'] == parent['source'] and
               [op['demo']['sha256'] for op in operand_docs] == [parent[k]['sha256'] for k in ('source', 'base')] and
               all(pin_demo(parent[k]['path']) == parent[k] for k in ('source', 'base', 'output')),
               'Exact proven older SSG 08 inputs and converted source operands required')
    hold, = [h for h in intents['hold_intervals'] if h['pawn'] == args.pawn and h['start'] == args.start]
    start, end, handle = hold['start'], hold['end'], hold['handle']
    io.require(any(h['start'] == start and h['end'] == end and h['handle'] == handle and h['pawn'] == args.pawn
                   for h in census['holds']) and hold['draw_intent_observed'] and
               handle not in {r['handle'] for r in previous_recipes} and 44 <= end - start <= 4096 and
               not set(signals['checkpoints']).intersection(range(start, end + 1)),
               'Distinct, bounded, source-observed SSG 08 draw without a checkpoint required')
    rows = [r['operands'] for op in operand_docs for r in op['rows']
            if r['handle'] == handle and r['tick'] in (start, end)]
    io.require(len(rows) == 4 and all(r == rows[0] for r in rows) and
               rows[0]['m_iItemDefinitionIndex'] == 40 and rows[0]['m_MeshGroupMask'] == 2,
               'Exact old and converted legacy SSG 08 mesh binding must agree at both edges')
    source_entry, = [a for a in signals['actors'] if a['actor']['pawn_wire'] == hold['pawn_wire']]
    source = checked(source_entry['signals'])
    actions = {}
    for event in intents['actions']:
        if event['pawn_wire'] != hold['pawn_wire'] or not start <= event['tick'] <= end:
            continue
        io.require(event['weapon']['handle'] == handle and event['tick'] not in actions and
                   event['kind'] in ('weapon_fire', 'weapon_zoom'), 'Unqualified event in the exact SSG 08 hold')
        actions[event['tick']] = event['kind']
    environment = proof['resource_bank']['environment']
    bank = ResourceBank(Path(proof['resource_bank']['manifest']['path']).parents[1],
        exporter=environment['exporter']['path'], vrf_library=Path(environment['libraries'][0]['path']).parent)
    raw_root = bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph')
    _, stock = stock_root(raw_root)
    root, branch = legacy_root(raw_root, stock)
    io.require(branch == proof['legacy_branch'] and bank.environment == environment, 'Installed SSG 08 graph changed')
    scope_ref, scope = calibrated_scope_profile()
    delta, records, stamps, witnesses = hold_recipe(signals, source, hold, actions, bank, branch, root, scope)
    points, prediction = native_points(plan, hold, rows[0], stamps, witnesses)
    bank.check_unchanged()

    support.mkdir()
    actor = source['actor']
    delta_ref = dump(support/'signals.json', dict(actor=actor, changes=delta))
    actor_ref = dump(support/'actor.json', dict(actor=actor, source_signals=delta_ref, recipes=records,
        spans=[dict(start=start + 1, end=end - 1, status='built_pending_native', reason=None),
               dict(start=end, end=end, status='gap', reason='restore')]))
    trace = dict(source=parent['source'], actors=[dict(actor=actor, trace=actor_ref)],
        counts=dict(built_pending_native=len(records), gap=1), gap_reasons={'restore': 1})
    trace_ref = dump(support/'trace.json', dict(trace, producer=io.pin(__file__), clock_proof=proof_ref,
        source_plan=plan_ref, census=census_ref, source_signals=source_entry['signals'], scope_profile=scope_ref,
        hold=hold, operand=rows[0], branch=branch, witnesses=witnesses, expected_native=prediction,
        entry_untouched=True, last_label_restores_base=True, production_qualified=False))

    base = parent['base']
    tools = Toolset()
    pins = {k: parent[k] for k in ('writer', 'resident_auditor', 'schema_reader')}
    io.require(all(io.pin(p['path']) == p for p in pins.values()), 'Pinned timeline tools changed')
    classes, packet_labels = class_and_packet_index(base['path'])
    ticks = list(range(start + 1, end + 1))
    io.require(set(ticks) <= set(packet_labels) and 0 in signals['checkpoints'], 'Converted packet extent differs')
    pawn_class, timing = timing_field(base['path'])
    lifetimes = Lifetimes(json.loads(subprocess.check_output(
        [str(tools.tool('inspect-entity-events')), base['path']], timeout=120)))
    apply_timeline(args.out, trace_pin=trace_ref, trace=trace, base=base, **pins,
        signals=dict(observed_ticks=ticks, checkpoints=[0],
                     weapon_generations={str(handle): signals['weapon_generations'][str(handle)]}),
        external_receipt=parent['external_base_receipt'], tools=tools, classes=classes, pawn_class=pawn_class,
        timing_path=timing, lifetimes=lifetimes)
    build_ref, build = document(args.out/'pilot.json')
    io.require(build['original_event_count'] == parent['original_event_count'] and build['original_events_unchanged'] and
               build['changed_packet_count'] == build['complete_observed_vectors_verified'] == len(ticks),
               'Output differs outside the source-bounded timing window')
    result = subprocess.run([str(tools.tool('demo-writer')), 'roundtrip', '--limit', '100000000',
        '--include-full-packets', build['output']['path']], capture_output=True, check=True, timeout=180)
    (args.out/'roundtrip.log').write_bytes(result.stdout + result.stderr)
    common = dict(plan, points=sorted(plan['points'] + points, key=lambda row: row['tick']),
        legacy_ssg08_hold_trace=trace_ref, legacy_ssg08_hold_build=build_ref)
    for role, demo in (('base', base), ('output', build['output'])):
        target = dict(common, candidate=demo)
        target.pop('ssg08_timing_probe')
        print(dump(support/(role + '-native-plan.json'), target), flush=True)
    print(json.dumps(prediction), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
