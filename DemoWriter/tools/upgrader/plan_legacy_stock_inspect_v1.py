"""Select original stock-knife inspect intervals with measured exit recipes."""
from collections import Counter, defaultdict

from .build_legacy_timing_timeline_pilot_v1 import timeline
from .current_capture_2000938.destination_dockcase_v1 import require
from .network_anim_timing_v1 import decode
from .numeric_report_io_v1 import document


SWITCHES = {42: {'CAK47', 'CWeaponMP9', 'CHEGrenade', 'CWeaponUSPSilencer'},
            59: {'CAK47', 'CWeaponAWP', 'CFlashbang'}}
MISS_STATES = {'primary_miss': 501, 'secondary_miss': 503}
BRANCH = {42: 86, 59: 89}


def endpoint(hold, actor, first):
    attacks = sorted((a['tick'], a['intent']) for a in actor['knife_actions']
                     if a['handle'] == hold['handle'] and first <= a['tick'] <= hold['end'])
    return attacks[0] if attacks else (hold['end']+1, 'switch')


def decide(episode, before, exit_row, rejoin, *, early_ct=False):
    """Use recorded lifetimes, exact original edges, and reviewed stock phases."""
    item = episode['item']
    start, stop, handle = (episode[k] for k in ('press', 'stop', 'handle'))
    mode = episode['mode']
    age = start-episode['equip']
    supported_age = 1 <= age <= 42 if item == 59 else (2 if early_ct else 10) <= age <= 43
    if not supported_age:
        return 'draw_age'
    if not episode['observed_equip']:
        return 'unobserved_equip'
    if episode['checkpoint']:
        return 'checkpoint_inside'
    if not episode['dense_packets']:
        return 'missing_ordinary_packets'
    if stop <= start:
        return 'overlapping_attack'
    edges = episode['edges']
    if len(edges) < 2 or edges[0]['tick'] != start or not edges[0]['held'] or edges[1]['held']:
        return 'unpaired_original_press'
    if not 1 <= edges[1]['tick']-start <= 16:
        return 'release_delay'
    if len(edges) != 2:
        # A brief re-press keeps the clock during the already active inspect.
        max_repeat = 39 if item == 59 else 26
        if (len(edges) != 4 or not edges[2]['held'] or edges[3]['held']
                or not edges[1]['tick'] < edges[2]['tick'] <= start+max_repeat
                or not edges[2]['tick'] < edges[3]['tick'] <= start+max_repeat+14):
            return 'unmeasured_repress_sequence'
    if not all(r.get('status') == 'built_pending_native' for r in (before, exit_row, rejoin)):
        return 'receiver_timing_gap'
    if before['state'] != 11 or before['handle'] != handle:
        return 'predecessor_draw_differs'
    if mode == 'switch':
        if not (exit_row['handle'] == rejoin['handle'] != handle and exit_row['outgoing_handle'] == handle
                and exit_row['outgoing_state'] == 10 and exit_row['state'] == 11):
            return 'other_switch_lifetime'
        if episode['incoming_class'] not in SWITCHES[item]:
            return 'unmeasured_switch_weapon'
        # The long stock T return was measured through the AK-47 handoff.
        if item == 59 and stop-start >= 320 and episode['incoming_class'] != 'CAK47':
            return 'unmeasured_late_switch'
        tree = decode(bytes.fromhex(exit_row['hex']))['root']['children']
        if len(tree) != 2 or tree[0]['key'] != BRANCH[item] or tree[1]['key'] == BRANCH[item]:
            return 'switch_graph_shape'
    else:
        measured_attack = stop-start < 320 if item == 59 else early_ct and stop-start <= 372
        if (not measured_attack or mode not in MISS_STATES or exit_row['handle'] != handle
                or rejoin['handle'] != handle or exit_row['state'] != MISS_STATES[mode]):
            return 'unmeasured_attack_exit'
    return None


def compile_plan(census, trace, signals, intents, *, early_ct=False):
    actor_entries = {r['actor']['pawn_wire']: r for r in trace['actors']}
    held = defaultdict(list)
    for row in intents['hold_intervals']:
        held[row['pawn_wire']].append(row)
    input_edges = defaultdict(list)
    for row in census['mapped_edges']:
        ctx = row['context']
        if ctx and ctx['live'] and ctx['item'] in BRANCH:
            input_edges[row['actor']].append(row)
    ordinary = set(signals['observed_ticks'])
    checkpoints = set(signals['checkpoints'])
    candidates = []
    for pawn, edges in input_edges.items():
        entry = actor_entries[pawn]
        ref, actor = document(entry['trace']['path'])
        require(ref == entry['trace'] and actor['actor'] == entry['actor'], 'Exact source actor trace required')
        scopes = []
        for hold in sorted(held[pawn], key=lambda h: h['start']):
            matched = [e for e in edges if hold['start'] <= e['tick'] <= hold['end']
                       and e['context']['handle'] == hold['handle']]
            draws = [e for e in matched if e['held'] and e['previous_state'] == 11]
            if not draws:
                continue
            first = draws[0]
            start = first['tick']
            stop, mode = endpoint(hold, actor, start)
            gen = hold['weapon_generation'] or {}
            episodes = dict(pawn=pawn, item=first['context']['item'], handle=hold['handle'],
                equip=hold['start'], press=start, stop=stop, mode=mode, draw_press_count=len(draws),
                observed_equip=hold['draw_intent_observed'] and
                    gen.get('class_name') == 'CKnife' and (gen['entity']|gen['serial']<<14) == hold['handle'],
                edges=[e for e in matched if e['tick'] < stop],
                dense_packets=all(t in ordinary for t in range(start-1, stop+2)),
                checkpoint=any(t in checkpoints for t in range(start-1, stop+2)))
            scopes.append(episodes)
        labels = sorted({t for e in scopes for t in (e['press']-1, e['stop'], e['stop']+1) if t in ordinary})
        rows = {r['tick']: r for r in timeline(actor, labels)}
        for e in scopes:
            before, exit_row, rejoin = (rows.get(t, {}) for t in (e['press']-1, e['stop'], e['stop']+1))
            e['incoming_handle'] = exit_row.get('handle')
            e['incoming_class'] = signals['weapon_generations'].get(str(e['incoming_handle']), {}).get('class_name')
            e['pending_reason'] = decide(e, before, exit_row, rejoin, early_ct=early_ct)
            e['press_server_tick'] = signals['origin'] + e['press']
            candidates.append(e)
    candidates.sort(key=lambda e: (e['press'], e['pawn']))
    counted = sum(e['draw_press_count'] for e in candidates)
    require(counted == census['counts']['live_stock_ct_draw_presses']+census['counts']['live_stock_t_draw_presses'],
            'Every recorded stock draw press must belong to an exact held lifetime')
    return candidates, dict(Counter(e['pending_reason'] or 'selected' for e in candidates))
