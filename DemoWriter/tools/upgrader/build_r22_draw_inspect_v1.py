"""Apply source-bound stock knife draw/inspect intervals to the r22 recorded timeline."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .build_viewmodel_draw_timing_v1 import f32, pack_tree
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, pin, require
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .derive_agent_control_v2 import envelope
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import scalar, serializer_paths
from .knife_inspect_clock_v1 import KnifeInspectClock, STOCK_CT_KNIFE
from .knife_inspect_natural_v1 import ReleasedKnifeInspectClock
from .network_anim_timing_v1 import decode
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .timing_signal_deltas_v1 import expand_signals
from .viewmodel_timing_sequence_v1 import compose_switch


OPENING = SCRATCH / 'r22-opening-inspect-builder-2000948-v1'
SOURCE = SCRATCH / 'r22-predicted-draw-clock-prehistory-2000948-v1'
OUT = SCRATCH / 'r22-draw-inspect-builder-2000948-v1'
NATURAL_OUT = SCRATCH / 'r22-draw-inspect-natural-builder-2000948-v1'
CT_OUT = SCRATCH / 'r22-draw-inspect-ct-builder-2000948-v1'
STATE = 'm_iWeaponGameplayAnimState'
STAMP = 'm_flWeaponGameplayAnimStateTimestamp'
ATTACKS = {'primary_miss': 501, 'secondary_miss': 503}


def choose_episodes(plan, last_label):
    """Keep the first source press per stock draw and admit the measured exits."""
    episodes, pending = [], []
    seen = {}
    for row in plan:
        if row['item'] != 59:
            continue
        key = row['pawn'], row['held'], row['equip']
        if key in seen:
            first = seen[key]
            require(row['press'] - first['press'] < 40
                    and row['next_observed_boundary'] == first['next_observed_boundary'],
                    'Repeated inspect differs from the tested repeated-press shape')
            first['repeat_presses'].append(row['press'])
            continue
        stop = row['next_observed_boundary']
        require(row['press'] < row['release'] < stop and 1 <= row['age'] <= 42,
                'Exact source stock draw, press and release required')
        mode = row['boundary_kind']
        current = dict(row, repeat_presses=[])
        seen[key] = current
        if mode == 'end_or_lifecycle':
            require(stop == last_label + 1 and row['held_until'] == last_label,
                    'Source lifetime boundary needs its own native exit control')
        else:
            require(row['dense_original_net_ticks'], 'Dense original packet clock required over an inspect lifetime')
            require(mode in ATTACKS or mode == 'weapon_switch' and row['incoming_item'] in (9, 43),
                    'Stock knife exit has a different action or incoming weapon')
        if stop - row['press'] >= 320:
            pending.append(current)
        else:
            episodes.append(current)
    return episodes, pending


def incoming_branch(payload, outgoing_key):
    root = decode(payload)['root']
    children = root['children']
    require(len(children) == 2 and children[0]['key'] == outgoing_key and children[1]['key'] != outgoing_key,
            'Expected distinct outgoing and incoming weapon branches')
    root['children'] = [children[1]]
    return pack_tree(root)


def intact_edges(episode):
    knife = episode['held']
    edges = episode['edges']
    require(all(e['changed'] and e['handle'] == knife and e['candidate_command_byte_exact'] for e in edges),
            'Intact original inspect edges for the exact held knife required')
    return edges


def choose_ct_episodes(plan):
    episodes = []
    for row in plan:
        if row['item'] != 42:
            continue
        start, release, stop = (row[k] for k in ('press', 'release', 'next_observed_boundary'))
        require(10 <= row['age'] <= 42 and 1 <= release-start <= 16 and release < stop
                and row['boundary_kind'] == 'weapon_switch' and row['dense_original_net_ticks']
                and row['incoming_item'] in (7, 34, 44, 61),
                'Stock CT episode requires measured draw, early release and switch')
        edges = intact_edges(row)
        require([(e['label'], e['held']) for e in edges[:2]] == [(start, True), (release, False)],
                'The stock CT inspect must start at the original press and release')
        repeated = []
        if len(edges) == 4:
            again, end = edges[2:]
            require(again['held'] and not end['held'] and release < again['label'] <= start+26
                    and again['label'] < end['label'] < stop and end['label'] <= start+40,
                    'Only the measured early repeated inspect may retain the original clock')
            repeated.append(again['label'])
        else:
            require(len(edges) == 2, 'Unmeasured stock CT inspect input sequence')
        episodes.append(dict(row, repeat_presses=repeated))
    return episodes


def release_sequence(episode):
    start, stop, knife = (episode[k] for k in ('press', 'next_observed_boundary', 'held'))
    edges = intact_edges(episode)
    require(len(edges) == 4, 'Four original inspect edges required')
    first, release, second, second_release = (e['label'] for e in edges)
    require([e['held'] for e in edges] == [True, False, True, False]
            and first == start and release == episode['release'] and start < release < second
            and second < second_release < stop and 1 <= second_release-second <= 16
            and stop-second < 320 and episode['boundary_kind'] == 'weapon_switch',
            'Original inspect, settled re-press and final switch schedule differs')
    return release, second


def generate(episode, rows, bank, *, source_signals=None):
    start = episode['press']
    stop = episode['next_observed_boundary']
    mode = episode['boundary_kind']
    knife = episode['held']
    item = episode.get('item', 59)
    require(rows[start-1]['state'] == 11 and rows[start-1]['handle'] == knife,
            'The unmodified predecessor must be the same stock draw')
    source_net = episode['press_server_tick']

    def check_held(tick):
        if source_signals is not None:
            observed = source_signals[tick]
            require(observed['handle'] == knife and observed['pawn']['m_lifeState'] == 0
                    and observed['weapon']['m_iItemDefinitionIndex'] == item,
                    f'Original held stock knife and live pawn required at {tick}')
        source = rows.get(tick)
        require(source is None and source_signals is not None or source is not None and
                source['handle'] == knife and source['state'] in (11, 50) and not source['checkpoint'],
                f'Exact same held stock knife required at {tick}')

    def held_update(result):
        return result['tick'], result['payload'], knife, result['gameplay_state'], result['timestamp'], knife

    released = None
    if item == 42:
        require(source_signals is not None, 'Original stock CT lifetime and item signals required')
        released = ReleasedKnifeInspectClock(bank, first_tick=start, release_tick=episode['release'],
                                             interval=1/64, weapon_index=knife&16383, weapon=STOCK_CT_KNIFE)
        for tick in range(start, stop):
            check_held(tick)
            yield held_update(released.advance(tick, server_tick=source_net+tick-start))
        clock = released.inspect
    elif source_signals is not None:
        release, second = release_sequence(episode)
        returned = ReleasedKnifeInspectClock(bank, first_tick=start, release_tick=release,
                                             interval=1/64, weapon_index=knife&16383)
        last_phase = None
        for tick in range(start, second):
            check_held(tick)
            out = returned.advance(tick, server_tick=source_net+tick-start)
            last_phase = out['phase']
            yield held_update(out)
        require(last_phase == 'idle', 'The original second inspect must follow settled idle')
        next_press, prior = second, 'settled_idle'
    else:
        next_press, prior = start, 'draw'
    if released is None:
        clock = KnifeInspectClock(bank, first_tick=next_press, prior_phase=prior, interval=1/64)
        stamp = f32((source_net+next_press-start) / 64)
        for tick in range(next_press, stop):
            check_held(tick)
            yield tick, clock.advance(tick), knife, 1000, stamp, knife
    if mode == 'end_or_lifecycle':
        return
    boundary, rejoin = rows[stop], rows[stop+1]
    require(not boundary['checkpoint'] and not rejoin['checkpoint'], 'Exact ordinary exit and rejoin required')
    data = bytes.fromhex(boundary['hex'])
    if mode == 'weapon_switch':
        require(boundary['handle'] == rejoin['handle'] == episode['incoming_handle'] and
                boundary['outgoing_handle'] == knife and boundary['outgoing_state'] == 10 and boundary['state'] == 11,
                'Source switch must keep the exact retiring knife and set incoming draw')
        incoming = incoming_branch(data, clock.profile['weapon_key'])
        outgoing = (clock.advance(stop) if released is None else
                    released.advance(stop, server_tick=source_net+stop-start)['payload'])
        payload = compose_switch(incoming, outgoing)
        state = 10
        stamp = f32((episode['press_server_tick'] + stop - start) / 64)
    else:
        require(boundary['handle'] == rejoin['handle'] == knife and boundary['state'] == ATTACKS[mode],
                'Exact existing primary or secondary miss required')
        payload = clock.cancel_into_attack(stop, data)
        state, stamp = boundary['state'], boundary['timestamp']
    yield stop, payload, knife, state, stamp, boundary['handle']
    state_subject = None if mode == 'weapon_switch' else knife
    yield stop+1, bytes.fromhex(rejoin['hex']), state_subject, rejoin['state'], rejoin['timestamp'], rejoin['handle']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--natural-return', action='store_true', help='Complete the remaining released inspect and repeat')
    mode.add_argument('--stock-ct', action='store_true', help='Add the source stock CT draw and inspect timelines')
    args = parser.parse_args()
    natural = args.natural_return
    ct = args.stock_ct
    out = CT_OUT if ct else NATURAL_OUT if natural else OUT
    fresh_directory(out)
    opening_ref, opening = document(OPENING/'build.json')
    original_plan_ref, original_plan = document(SOURCE/'opening-knife-plan.json')
    plan_ref, plan = document(SCRATCH/'r22-draw-inspect-episodes-2000948-v1.json')
    proof_ref, proof = document(SCRATCH/'stock-t-draw-inspect-2000948-v1/compiled-draw-inspect-proof.json')
    trace_ref, trace = document(original_plan['timing_trace']['path'])
    parent, source = opening['output'], opening['source']
    require(source == plan['source'] == trace['source'] == pin_demo(source['path']) and
            parent == pin_demo(parent['path']) and trace_ref == original_plan['timing_trace'] and
            sum(r['incoming_exact'] for r in proof['compiled_exits']) == 124,
            'Exact original, opening-inspect parent and verified stock controls required')
    episodes, pending = choose_episodes(plan['rows'], original_plan['source_last_packet_label'])
    require(len(episodes) == 9 and len(pending) == 1 and pending[0]['press'] == 1567,
            'Expected nine supported original held lifetimes and the known natural-outro gap')
    _, timing_root = document(original_plan['timing']['path'])
    _, timing = document(timing_root['timing']['path'])
    writer, reader = timing['writer'], timing['schema_reader']
    require(all(pin(x['path']) == x for x in (writer, reader)), 'Exact reviewed patch and schema tools required')
    classes, labels = class_and_packet_index(parent['path'])
    pc, vector = timing_field(parent['path'])
    require(pc == classes['CCSPlayerPawn'], 'Current pawn vector field required')
    wc = classes['CKnife']
    paths = serializer_paths(reader['path'], parent['path'], 'CKnife', [STATE, STAMP, 'm_hOwnerEntity'])
    active = serializer_paths(reader['path'], parent['path'], 'CCSPlayerPawn', ['m_hActiveWeapon'])['m_hActiveWeapon']
    resource = proof['resources']
    natural_proof = previous_build = ct_proofs = None
    if natural:
        natural_proof, natural_data = document(
            SCRATCH/'stock-t-draw-inspect-natural-2000948-v1/compiled-natural-inspect-proof.json')
        require(natural_data['natural_vectors'] == 3186 and natural_data['repeated_vectors'] == 79,
                'Complete recorded natural and repeated stock T histories required')
        previous_build, previous = document(OUT/'build.json')
        require(previous['parent'] == parent and previous['source'] == source
                and previous['plan'] == plan_ref and previous['stock_proof'] == proof_ref
                and previous['pending'] == pending and pin_demo(previous['output']['path']) == previous['output'],
                'Exact bounded-inspect candidate required')
        parent = previous['output']
        episodes, pending = pending, []
        resource = natural_data['resource_bank']
    if ct:
        ct_main, native = document(SCRATCH/'stock-ct-draw-inspect-2000948-v1/stock-ct-inspect-clock-proof.json')
        ct_repeat, repeat = document(SCRATCH/'stock-ct-draw-inspect-repeat-ak-2000948-v1/stock-ct-inspect-clock-proof.json')
        require(len(native['outcomes']) == 7 and sum(r['exact'] for r in native['outcomes']) == 2122 and
                len(repeat['outcomes']) == 4 and repeat['repeat_controls'] == 2 and
                all(r['exact'] == r['compared'] and r['switch_exact']
                    for r in native['outcomes']+repeat['outcomes']),
                'All exact released, repeated and switch controls required')
        ct_proofs = [ct_main, ct_repeat]
        previous_build, previous = document(NATURAL_OUT/'build.json')
        require(previous['source'] == source and previous['plan'] == plan_ref and not previous['pending']
                and previous['natural_proof'] is not None and pin_demo(previous['output']['path']) == previous['output'],
                'Exact stock T candidate with its completed natural return required')
        parent = previous['output']
        episodes, pending = choose_ct_episodes(plan['rows']), []
        require(len(episodes) == 9, 'Nine original stock CT draw inspect lifetimes required')
        resource = repeat['asset']
    env = resource['environment']
    bank = ResourceBank(Path(resource['manifest']['path']).parents[1], exporter=env['exporter']['path'],
                        vrf_library=Path(env['libraries'][0]['path']).parent)
    actors = {}
    for entry in trace['actors']:
        ref, actor = document(entry['trace']['path'])
        require(ref == entry['trace'], 'Original actor timing trace changed')
        actors[actor['actor']['pawn_wire']] = actor

    writes, expect, needs, widths = [], {}, defaultdict(set), {}
    selected, source_cache = [], {}

    def field(t, h, cls, p, kind, v, *, write):
        identity = t, h&16383, cls, h>>14
        path = tuple(p)
        key = *identity, path
        require(key not in expect, f'Duplicate inspect field at {key}')
        needs[identity].add(path)
        expect[key] = v
        if write:
            writes.append(dict(tick=t, entity_index=h&16383, class_id=cls, serial=h>>14,
                               field_path=p, value=dict(type=kind, value=v)))

    for episode in episodes:
        pawn, knife = episode['pawn'], episode['held']
        actor = actors[pawn]
        rows = {r['tick']: r for r in actor['recipes']}
        original = None
        if natural or ct:
            if pawn not in source_cache:
                ref, observed = document(actor['source_signals']['path'])
                require(ref == actor['source_signals'] and observed['actor'] == actor['actor'],
                        'Exact original held timeline required through the released inspect')
                source_cache[pawn] = {r['tick']: r for r in expand_signals(
                    observed['changes'], range(1, original_plan['source_last_packet_label']+1))}
            original = source_cache[pawn]
        generated = list(generate(episode, rows, bank, source_signals=original))
        begin, end = generated[0][0], generated[-1][0]
        require(set(range(begin-1, end+1)) <= set(labels), 'Inspect writes require ordinary source labels')
        inspect_count = sum(r[3] == 1000 for r in generated)
        selected.append(dict(pawn=pawn, begin=begin, end=end, inspect_count=inspect_count,
                             end_mode=episode['boundary_kind'], repeated=episode['repeat_presses']))
        field(begin-1, pawn, pc, active, 'u32', knife, write=False)
        field(begin-1, knife, wc, paths[STATE], 'u32', 11, write=False)
        for t, blob, subject, state, stamp, held in generated:
            field(t, pawn, pc, vector, 'u32', len(blob), write=True)
            for i,b in enumerate(blob):
                field(t, pawn, pc, [*vector, i], 'u32', b, write=True)
            field(t, pawn, pc, active, 'u32', held, write=False)
            widths[pawn, t] = len(blob)
            if subject is not None:
                field(t, subject, wc, paths[STATE], 'u32', state, write=True)
                field(t, subject, wc, paths[STAMP], 'f32', f32(stamp), write=True)
                field(t, subject, wc, paths['m_hOwnerEntity'], 'u32', pawn, write=False)

    require(sum(r['inspect_count'] for r in selected) == (1408 if ct else 358 if natural else 940),
            'Expected exact source inspect coverage')
    max_width = max(widths.values())
    for (pawn, t), width in widths.items():
        for i in range(width, max_width+1):
            field(t, pawn, pc, [*vector, i], 'u32', '<absent/default>', write=False)

    out.mkdir()
    schedule = dump(out/'schedule.json', dict(writes=writes))
    output = out/'candidate.dem'
    done = subprocess.run([writer['path'], '--replace-existing-delta-writes', parent['path'], schedule['path'], str(output)],
                          capture_output=True, text=True, encoding='utf8', timeout=180)
    require(done.returncode == 0, f'Exact stock draw-inspect write failed: {done.stdout} {done.stderr}')
    (out/'writer.log').write_text(done.stdout, encoding='utf8')
    tools = Toolset()

    def run(name, *args):
        return subprocess.check_output([str(tools.tool(name)), *map(str,args)], encoding='utf8', timeout=180)

    query = dump(out/'query.tmp.json', dict(queries=[
        dict(tick=t, entity_id=entity, class_id=cls, serial=serial, field_paths=sorted(fields))
        for (t,entity,cls,serial),fields in sorted(needs.items())]))
    try:
        findings = json.loads(run('audit-entity-fields', output, query['path']))
    finally:
        retire(Path(query['path']), out)
    checked = set()
    for r in findings:
        key = r['tick'], r['entity_id'], r['class_id'], r['serial'], tuple(r['field_path'])
        require(key in expect and key not in checked, f'Unexpected resident field {key}')
        expected = expect[key]
        actual = r['value'] if expected == '<absent/default>' else scalar(r['value'])
        if isinstance(expected, float):
            actual = f32(actual)
        require(actual == expected, f'Resident inspect mismatch at {key}: {actual} != {expected}')
        checked.add(key)
    require(checked == expect.keys(), 'Incomplete typed inspect readback')
    touched = {r['tick'] for r in writes}
    changes = envelope(read_demo(parent['path']), read_demo(output), touched)
    events = event_rows(Path(source['path']))
    require(len(events) == 768 and events == event_rows(Path(parent['path'])) == event_rows(output),
            'Original event sequence differs')
    for command in (['verify'], ['roundtrip','--limit','100000000','--include-full-packets']):
        (out/(command[0]+'.log')).write_text(run('demo-writer', *command, output), encoding='utf8')
    tools.check_unchanged()
    print(dump(out/'build.json', dict(schema='r22-source-built-draw-inspect.v1', producer=pin(__file__),
        original_plan=original_plan_ref, source=source, parent=parent, opening_inspect=opening_ref,
        plan=plan_ref, stock_proof=proof_ref, timing_trace=trace_ref, schedule=schedule,
        natural_proof=natural_proof, previous_build=previous_build, stock_ct_proofs=ct_proofs,
        output=pin_demo(output), authored=selected, pending=pending, audited_fields=len(checked),
        changed_packets=changes, preserved_events=len(events), conversion_qualified=False, promoted=False)))


if __name__ == '__main__':
    main()
