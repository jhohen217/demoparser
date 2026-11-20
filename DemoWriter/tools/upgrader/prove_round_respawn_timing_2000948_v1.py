"""Score installed animation clocks through a native Bayonet-to-Glock respawn."""

import argparse
from pathlib import Path

from tools.source_weapon_events import read_events

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .extract_legacy_action_intents_v1 import event_projection
from .gun_timing_clock_v1 import GunTimingClock
from .knife_attack_timing_v1 import KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .numeric_report_io_v1 import document
from .round_respawn_timing_v1 import BayonetGlockRespawn
from .source_gameplay_timestamp_v1 import state_timestamp
from .source_knife_intents_v1 import knife_intent
from .source_weapon_timing_sequence_v1 import draw_clock


def prove(reference, bank):
    ref, data = document(reference)
    io.require(data['schema'] == 'native-viewmodel-deletion-switch-reference.v1' and
               data['frames_saved'] == 0 and pin_demo(data['source']['path']) == data['source'],
               'Exact owned SourceTV reference required')
    pawn = data['pawn_identity']
    identity = pawn['index'], pawn['class_id'], pawn['serial']
    events = read_events(Path(data['source']['path']))
    samples = {s['tick']: s for s in data['samples']}
    spawn_ticks = set()
    for event in events:
        if event['name'] == 'player_spawn':
            projected = event_projection(event['keys']['userid_pawn'])
            if (projected['index15'], projected['serial_low10']) == (identity[0], identity[2] & 1023):
                spawn_ticks.add(event['tick'])
    [edge] = sorted(set(samples) & spawn_ticks & {s['tick'] for s in samples.values() if 'deleted_outgoing' in s})
    io.require(any(e['name'] == 'round_prestart' and e['tick'] == edge for e in events),
               'Exact round reset event required')
    switch, prior = samples[edge], samples[edge - 1]
    retired = switch['deleted_outgoing']
    old, new = retired['handle'], switch['active_handle']
    old_fields = prior['weapon_states'][str(old)]
    new_fields = switch['weapon_states'][str(new)]
    bayonet = 'weapon_bayonet'
    glock = 'weapon_glock'
    io.require(old == prior['active_handle'] == switch['outgoing_handle'] and str(old) not in switch['weapon_states'] and
               retired['last_live_tick'] == edge - 1 and not retired['current_snapshot_present'] and
               retired['live_generation_evidence']['class_name'] == 'CKnife' and
               retired['live_generation_evidence']['serial'] == old >> 14 and
               retired['event']['tick'] == edge and retired['event']['class_name'] == 'CBaseModelEntity' and
               retired['event']['entity'] == old & 16383 and retired['event']['serial'] != old >> 14 and
               old_fields['ownership_role'] == new_fields['ownership_role'] == 'owned' and
               old_fields['m_nSubclassID'] == 3348867158 and new_fields['m_iItemDefinitionIndex'] == 4 and
               new_fields['m_nDeployTick'] == switch['recorded_server_tick'],
               'Exact retired Bayonet generation and incoming Glock spawn fields required')
    interval = data['interval']
    io.require(interval == 1/64, 'Current 64 Hz control required')
    attacks = []
    first = min(samples)
    for tick in range(first + 1, edge):
        a, b = samples[tick - 1], samples[tick]
        if a['active_handle'] != old or b['active_handle'] != old:
            continue
        action = knife_intent(a['weapon_states'][str(old)], b['weapon_states'][str(old)], primary_fire=False,
                              server_tick=b['recorded_server_tick'], interval=interval)
        if action:
            attacks.append((tick, action))
    if attacks:
        [(start, action)] = attacks
        io.require(action == 'secondary_miss', 'Only the measured secondary miss is scored by this control')
        knife = KnifeAttackClock(bank, bayonet, tick=start, interval=interval, action_scale=1, intent=action,
                                 weapon_index=old & 16383)
    else:
        start = edge + old_fields['m_nDeployTick'] - switch['recorded_server_tick']
        clock = draw_clock(bank, bayonet, 'knife', tick=start, interval=interval, action_scale=1)
        _, graph, clips = bank.weapon(bayonet)
        knife = KnifeIdleClock(clock, graph, clips, weapon_index=old & 16383, interval=interval,
                              action_scale=1, active_state=11, attack=False)
    preceding = None
    for tick in range(start, edge):
        server_tick = switch['recorded_server_tick'] + tick - edge
        preceding = knife.advance(tick, server_tick=server_tick)
        # Acquisition itself can contain the previous held graph.
        if tick in samples and tick > start:
            sample = samples[tick]
            io.require(sample['active_handle'] == old and preceding['payload'].hex() == sample['native_hex'] and
                       preceding['gameplay_state'] == sample['weapon_states'][str(old)]['m_iWeaponGameplayAnimState'],
                       'Outgoing source clock differs at '+str(tick))
    gun = GunTimingClock(*bank.weapon(glock), glock, first_tick=edge+1, interval=interval, action_scale=1,
                         seed='draw', initial_ammo=new_fields['m_iClip1'], empty_overlay_tracks=True)
    respawn = BayonetGlockRespawn(tick=edge, knife_clock=knife, glock_clock=gun)
    timestamp = state_timestamp('gun', None, server_tick=switch['recorded_server_tick'],
                                interval=interval, fields=new_fields, deploy=True)
    rows = []
    for tick in range(edge, edge+21):
        sample = samples[tick]
        result = respawn.advance(tick, server_tick=sample['recorded_server_tick'])
        fields = sample['weapon_states'][str(new)]
        io.require(sample['active_handle'] == new and result['payload'].hex() == sample['native_hex'] and
                   result['gameplay_state'] == fields['m_iWeaponGameplayAnimState'] and
                   timestamp == fields['m_flWeaponGameplayAnimStateTimestamp'] and
                   result['outgoing_gameplay_state'] is None, 'Respawn output differs at '+str(tick))
        if tick <= edge + 2:
            rows.append(dict(tick=tick, mode=result['outgoing_mode'], hex=result['payload'].hex(),
                             state=result['gameplay_state'], timestamp=timestamp))
    return dict(reference=ref, spawn_tick=edge, starting_phase=preceding['phase'], retirement=retired['event'],
                scored=21, first_rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--references', type=Path, nargs=3, required=True)
    parser.add_argument('--resource-bank', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    _, index = document(args.resource_bank/'bank.json')
    env = index['environment']
    bank = ResourceBank(args.resource_bank, exporter=env['exporter']['path'],
                        vrf_library=Path(env['libraries'][0]['path']).parent)
    cases = [prove(path, bank) for path in args.references]
    io.require({case['starting_phase'] for case in cases} == {'attack', 'idle'} and
               len({case['spawn_tick'] for case in cases}) == 3, 'Three distinct respawn edges required')
    print(dump(args.out, dict(schema='bayonet-glock-round-respawn.2000948.v1', producer=io.pin(__file__),
                             clock=io.pin(Path(__file__).with_name('round_respawn_timing_v1.py')),
                             resource_bank=bank.receipt(), cases=cases, exact_rows=sum(c['scored'] for c in cases),
                             conversion_qualified=False, frames_saved=0)))


if __name__ == '__main__':
    main()
