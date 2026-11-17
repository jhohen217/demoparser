"""Score source-inferred default-knife misses without using native recipe inputs."""
import argparse
import json
from pathlib import Path

from .build_legacy_timing_trace_v1 import knife_cooldown_without_fire
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .knife_attack_timing_v1 import KnifeAttackClock


def prove(reference, bank):
    ref, data = io.document(reference)
    io.require(data['schema'] == 'native-viewmodel-switch-reference.v1'
               and pin_demo(data['source']['path']) == data['source'], 'Unchanged native source required')
    events = list(source_weapon_events.read_events(Path(data['source']['path'])))
    # A miss-only control can identify the state codes; a real match cannot
    # assume that a fire event or cooldown distinguishes a miss from a hit.
    io.require(not any(e['name'] == 'player_hurt' for e in events), 'Control contains hits')
    primary = set()
    for event in events:
        if event['name'] != 'weapon_fire' or event['keys']['weapon'] not in ('weapon_knife','weapon_knife_t'):
            continue
        pawn = event_projection(event['keys']['userid_pawn'])
        if pawn['index15'] == data['pawn_identity']['index']:
            io.require(pawn['serial_low10'] == data['pawn_identity']['serial'] & 1023,
                       'Knife fire event generation differs')
            primary.add(event['tick'])
    samples = data['samples']
    items = {s['weapon_states'][str(s['active_handle'])]['m_iItemDefinitionIndex'] for s in samples}
    io.require(len(items) == 1 and next(iter(items)) in (42,59), 'One default-knife identity required')
    weapon = {42:'weapon_knife',59:'weapon_knife_t'}[next(iter(items))]
    io.require([s['tick'] for s in samples] == list(range(*[samples[0]['tick'], samples[-1]['tick']+1])),
               'Consecutive reference ticks required')
    # The packet NET tick is one update ahead of the accepted-input clock in
    # this recording. Measure that relationship from primary source shot times;
    # never borrow a native gameplay-state timestamp to align secondary input.
    lags = set()
    for sample in samples:
        if sample['tick'] in primary:
            state = sample['weapon_states'][str(sample['active_handle'])]
            accepted = state['m_fLastShotTime'] / data['interval']
            io.require(abs(accepted-round(accepted)) < 1e-5, 'Subtick knife input is unqualified')
            lags.add(sample['recorded_server_tick']-round(accepted))
    io.require(len(lags) == 1 and 0 <= next(iter(lags)) <= 2, 'Ambiguous source input/NET clock alignment')
    lag = next(iter(lags))
    actions = {}; clock = None; compared = exact = states_exact = 0; mismatches = []
    prior = None
    for sample in samples:
        tick = sample['tick']; handle = sample['active_handle']
        state = sample['weapon_states'][str(handle)]
        io.require(state['ownership_role'] == 'owned'
                   and state['m_flWeaponActionPlaybackRate'] == 1 and sample['outgoing_handle'] is None,
                   'This proof requires an uninterrupted owned default-knife window')
        if prior is not None:
            io.require(prior['active_handle'] == handle, 'Weapon generation changed')
            before = prior['weapon_states'][str(handle)]
            if tick in primary:
                io.require(state['m_fLastShotTime'] > before['m_fLastShotTime'],
                           'Knife primary event lacks its accepted shot clock')
                actions[tick] = 'primary_miss'
            elif knife_cooldown_without_fire(before, state,
                    server_tick=sample['recorded_server_tick'], interval=data['interval']):
                # Qualification is deliberately limited to the measured
                # full-tick 1s secondary cooldown, with unchanged last-shot.
                io.require(data['interval'] == 1/64 and all(
                    state['m_nNext'+side+'AttackTick'] - (sample['recorded_server_tick']-lag) == 64
                    and state['m_flNext'+side+'AttackTickRatio'] == 0 for side in ('Primary', 'Secondary')),
                    'Unknown eventless knife cooldown')
                actions[tick] = 'secondary_miss'
        if tick in actions:
            clock = KnifeAttackClock(bank, weapon, tick=tick, interval=data['interval'],
                                     action_scale=1, intent=actions[tick])
        if clock is not None:
            result = clock.advance(tick); compared += 1
            equal = result['payload'].hex() == sample['native_hex']
            state_equal = result['gameplay_state'] == state['m_iWeaponGameplayAnimState']
            exact += equal; states_exact += state_equal
            if not (equal and state_equal):
                mismatches.append(dict(tick=tick,vector_equal=equal,state_equal=state_equal))
        prior = sample
    io.require(compared > 0 and len(actions) >= 6 and len(set(actions.values())) == 2,
               'Both repeated knife intents must be observed')
    io.require(not mismatches, 'Source-built knife timing differs from native: '+str(mismatches[:8]))
    return dict(reference=ref, source=data['source'], weapon=weapon, observed_window=data['window'],
        scored_window=[min(actions),samples[-1]['tick']], ticks=compared,
        full_vectors_exact=exact, gameplay_states_exact=states_exact,
        actions=[dict(tick=t,intent=a) for t,a in sorted(actions.items())],
        timing_equivalent_resources=clock.profile['timing_equivalent_resources'],
        native_recipe_bytes_used_as_inputs=False, native_gameplay_state_used_as_input=False,
        source_input_to_net_tick_lag=lag, clip_choice_resolved=False, miss_only_control=True, frames_saved=0)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('reference','resource-bank','exporter','vrf-library','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);fresh_directory(args.out)
    bank=ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    result=prove(args.reference,bank)
    sources=('knife_attack_timing_v1.py','build_legacy_timing_trace_v1.py',
        'viewmodel_timing_sequence_v1.py','build_viewmodel_draw_timing_v1.py',
        'network_anim_timing_v1.py','source_action_timing_v1.py')
    report=dict(schema='source-knife-attack-timing-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in sources],
        resource_bank=bank.receipt(),result=result,conversion_qualified=False,promoted=False)
    args.out.mkdir();(args.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('ticks','full_vectors_exact','gameplay_states_exact','actions')}))


if __name__=='__main__':main()
