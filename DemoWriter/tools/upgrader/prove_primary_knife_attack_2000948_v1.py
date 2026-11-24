"""Verify an installed primary attack clock against a closed native recording."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .audit_viewmodel_switches_v1 import main as audit
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .knife_attack_timing_v1 import INTENT_STATES, attack_profile, idle_limit
from .knife_idle_timing_v1 import KnifeIdleClock
from .numeric_report_io_v1 import document
from .prove_knife_attack_timing_v1 import control_weapon
from .source_gameplay_timestamp_v1 import state_timestamp
from .source_knife_intents_v1 import knife_intent
from .viewmodel_timing_sequence_v1 import DrawIdleClock


ATTACKS = {'primary_hit': 'attack_knife_lighthit', 'primary_miss': 'attack_knife_lightmiss'}
SCORED_TICKS = 96


def event_ticks(source, pawn):
    primary, damage = set(), {}
    for event in source_weapon_events.read_events(Path(source['path'])):
        name, tick, keys = event['name'], event['tick'], event['keys']
        if name not in ('weapon_fire', 'player_hurt') or 'knife' not in keys['weapon']:
            continue
        owner = event_projection(keys['userid_pawn' if name == 'weapon_fire' else 'attacker_pawn'])
        if (owner['index15'], owner['serial_low10']) != pawn:
            continue
        if name == 'weapon_fire':
            io.require(tick not in primary, 'Multiple primary events at the same tick')
            primary.add(tick)
        else:
            io.require(tick not in damage, 'Multiple contacts at the same tick')
            damage[tick] = (keys['dmg_health'], keys['dmg_armor'])
    return primary, damage


def attack_clock(root, graph, clips, profile, weapon, *, start, handle, interval, scale, intent):
    clock = DrawIdleClock(root, graph, profile['attack'], profile['idle'], profile['state'], profile['transition'],
                          weapon, first_held_tick=start, interval=interval, action_scale=scale)
    clock.source_idle_limit = idle_limit(graph, profile['idle'], clock.completion, interval, scale)
    return KnifeIdleClock(clock, graph, clips, weapon_index=handle & 16383, interval=interval,
                          action_scale=scale, active_state=INTENT_STATES[intent], attack=True)


def prove(reference, bank, item, intent, *, recorded_client=None):
    io.require(reference['schema'] == 'native-viewmodel-switch-reference.v1' and reference['interval'] == 1/64
               and pin_demo(reference['source']['path']) == reference['source'], 'Exact native 64 Hz source required')
    samples = reference['samples']
    weapon, variant = control_weapon(reference, samples, item, recorded_client=recorded_client)
    handle = variant['handle']
    identity = reference['pawn_identity']
    primary, damage = event_ticks(reference['source'], (identity['index'], identity['serial'] & 1023))
    by_tick = {sample['tick']: sample for sample in samples}
    starts = sorted(primary & by_tick.keys())
    io.require(len(starts) >= 3, 'At least three distinct primary attacks required')
    root, graph, clips = bank.weapon(weapon)
    profile = attack_profile(graph, clips, attack_id=ATTACKS[intent])
    interval = reference['interval']
    rows = []
    for start in starts:
        window = range(start, start + SCORED_TICKS)
        io.require(all(tick in by_tick for tick in [start - 1, *window]) and primary.intersection(window) == {start}
                   and not damage.keys() & set(range(start + 1, window.stop)), 'Isolated dense attack window required')
        hit = damage.get(start)
        io.require(hit is None or (intent == 'primary_hit' and hit == (40, 0)),
                   'Expected clean miss, world contact or unarmored front contact required')
        before = by_tick[start - 1]['weapon_states'][str(handle)]
        first = by_tick[start]
        initial = first['weapon_states'][str(handle)]
        io.require(knife_intent(before, initial, primary_fire=True, server_tick=first['recorded_server_tick'],
                                interval=interval, damage=hit[0] if hit else None) == intent,
                   'Observed input cooldown must identify the exact primary intent')
        clock = attack_clock(root, graph, clips, profile, weapon, start=start, handle=handle,
                             interval=interval, scale=1, intent=intent)
        state = INTENT_STATES[intent]
        timestamp = state_timestamp('knife', intent, server_tick=first['recorded_server_tick'],
                                    interval=interval, fields=initial)
        for tick in window:
            sample = by_tick[tick]
            fields = sample['weapon_states'][str(handle)]
            io.require(sample['active_handle'] == handle and sample['outgoing_handle'] is None
                       and fields['ownership_role'] == 'owned' and fields['m_flWeaponActionPlaybackRate'] == 1,
                       'Uninterrupted owned primary attack required')
            server = sample['recorded_server_tick']
            built = clock.advance(tick, server_tick=server)
            if built['gameplay_state'] != state:
                state = built['gameplay_state']
                timestamp = state_timestamp('knife', None, server_tick=server, interval=interval, fields=fields)
            io.require(built['payload'].hex() == sample['native_hex']
                       and state == fields['m_iWeaponGameplayAnimState']
                       and timestamp == fields['m_flWeaponGameplayAnimStateTimestamp'],
                       f'Primary clock mismatch at tick {tick}: vector {built["payload"].hex()} vs {sample["native_hex"]}')
        rows.append(dict(tick=start, damage=list(hit) if hit else None, exact_ticks=SCORED_TICKS))
    return dict(weapon=weapon, variant=variant, intent=intent, attack_id=ATTACKS[intent],
                resources=profile['timing_equivalent_resources'], attack_seconds=profile['attack']['m_flDuration'],
                rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ('capture', 'resource-bank', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--item', type=int, required=True)
    parser.add_argument('--intent', choices=tuple(ATTACKS), required=True)
    args = parser.parse_args()
    _, capture = document(args.capture)
    pawn = capture['local_player']['pawn_wire_handle']
    source = capture['recorded_demo']
    primary, _ = event_ticks(source, (pawn & 16383, (pawn >> 14) & 1023))
    io.require(len(primary) >= 3, 'Recording did not contain three primary attacks')
    audit(['--capture', str(args.capture), '--out', str(args.out),
           '--from-tick', str(min(primary) - 1), '--to-tick', str(max(primary) + SCORED_TICKS - 1)])
    ref, reference = document(args.out / 'reference.json')
    _, index = document(args.resource_bank / 'bank.json')
    env = index['environment']
    bank = ResourceBank(args.resource_bank, exporter=env['exporter']['path'],
                        vrf_library=Path(env['libraries'][0]['path']).parent)
    result = prove(reference, bank, args.item, args.intent)
    print(dump(args.out / 'proof.json', dict(schema='economy-knife-primary-clock.2000948.v1',
               producer=io.pin(__file__), reference=ref, source=source, resource_bank=bank.receipt(),
               frames_saved=0, **result)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
