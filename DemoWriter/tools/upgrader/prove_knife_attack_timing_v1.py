"""Score source-built default-knife actions and driver-based idle cycles."""
import argparse
import json
from pathlib import Path

from .source_knife_intents_v1 import knife_intent
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .installed_item_models_v1 import item_models
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .weapon_idle_driver_v2 import driver_profile


def control_weapon(data, samples, economy_item, *, recorded_client=None):
    states = [sample['weapon_states'][str(sample['active_handle'])] for sample in samples]
    items = {s['m_iItemDefinitionIndex'] for s in states}
    if economy_item is None:
        io.require(len(items) == 1 and next(iter(items)) in (42,59), 'One default-knife identity required')
        return {42:'weapon_knife',59:'weapon_knife_t'}[next(iter(items))], None
    expected = item_models([economy_item])['items'][0]
    pin, capture = io.document(data['capture']['path'])
    client = driver_profile()['client'] if recorded_client is None else recorded_client
    io.require(pin == data['capture'] and capture['owned_process_closed'] and capture['process_exit_code'] == 0
               and capture['frames_saved'] == 0 and capture['recorded_demo'] == data['source']
               and capture['runtime_unchanged']
               and capture['modules']['client.dll']['sha256'] == client['sha256'],
               'Closed exact economy knife recording required')
    handles = {sample['active_handle'] for sample in samples}
    io.require(len(handles) == 1 and len(items) == 1, 'Economy knife generation changed')
    handle = next(iter(handles))
    witnessed = [row['model'] for row in capture.get('knife_cohort',())
                 if row['item'] == economy_item and row['handle'] == handle]
    if capture.get('knife_variant_requested') == economy_item:
        witnessed += [sample['weapon']['model_name'] for sample in capture['samples']
                      if sample['active_weapon_wire_handle'] == handle]
    io.require(witnessed and set(witnessed) == {expected['model']}, 'Exact held economy knife model required')
    identities = {(s['m_nSubclassID'],s['m_hModel']) for s in states}
    io.require(len(identities) == 1, 'Economy knife subclass or resident model changed')
    subclass, model = next(iter(identities))
    return expected['name'], dict(item=economy_item, model=expected['model'], handle=handle,
                                  carrier=next(iter(items)), subclass=subclass, resident_model=model)


def prove(reference, bank,*,idle_control=False,economy_item=None):
    ref, data = io.document(reference,maximum=8*1024**2 if economy_item else 2*1024**2)
    io.require(data['schema'] == 'native-viewmodel-switch-reference.v1'
               and pin_demo(data['source']['path']) == data['source'], 'Unchanged native source required')
    samples = data['samples']
    weapon, variant = control_weapon(data, samples, economy_item)
    events = list(source_weapon_events.read_events(Path(data['source']['path'])))
    damage={}
    for event in events:
        if event['name']!='player_hurt' or event['keys'].get('weapon') not in ('knife',weapon.removeprefix('weapon_')):continue
        pawn=event_projection(event['keys']['attacker_pawn'])
        if pawn['index15']!=data['pawn_identity']['index']:continue
        io.require(pawn['serial_low10']==data['pawn_identity']['serial']&1023
            and event['tick'] not in damage,'Ambiguous source knife damage')
        damage[event['tick']]=event['keys']['dmg_health']
    primary = set()
    for event in events:
        if event['name'] != 'weapon_fire' or event['keys']['weapon'] not in ('weapon_knife','weapon_knife_t',weapon):
            continue
        pawn = event_projection(event['keys']['userid_pawn'])
        if pawn['index15'] == data['pawn_identity']['index']:
            io.require(pawn['serial_low10'] == data['pawn_identity']['serial'] & 1023,
                       'Knife fire event generation differs')
            primary.add(event['tick'])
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
    pawn=data['pawn_identity'];identity=(pawn['index'],pawn['class_id'],pawn['serial'])
    sequence=SourceWeaponTimingSequence(bank,pawn_index=pawn['index'],class_id=pawn['class_id'],
        serial=pawn['serial'],interval=data['interval'],action_scale=1,empty_overlay_tracks=True)
    actions = {}; started = False; compared = exact = states_exact = checkpoints = 0; mismatches = [];gaps=[];resources=[];idle_events={}
    prior = None
    for sample in samples:
        tick = sample['tick']; handle = sample['active_handle']
        state = sample['weapon_states'][str(handle)]
        io.require(state['ownership_role'] == 'owned'
                   and state['m_flWeaponActionPlaybackRate'] == 1 and sample['outgoing_handle'] is None,
                   'This proof requires an uninterrupted owned knife window')
        if prior is not None:
            io.require(prior['active_handle'] == handle, 'Weapon generation changed')
            before = prior['weapon_states'][str(handle)]
            action=knife_intent(before,state,primary_fire=tick in primary,
                server_tick=sample['recorded_server_tick'],interval=data['interval'],damage=damage.get(tick))
            if action:actions[tick]=action
        seed='knife_attack' if tick in actions and not started else None
        if tick in actions:started=True
        if started:
            try:
                result=sequence.advance(tick=tick,identity=identity,weapon_handle=handle,weapon=weapon,
                    ammo=state['m_iClip1'],action=actions.get(tick),seed=seed,server_tick=sample['recorded_server_tick'])
            except ValueError as error:
                if 'Knife idle-breaker intent required' not in str(error):raise
                gaps.append(tick);started=False
                sequence=SourceWeaponTimingSequence(bank,pawn_index=pawn['index'],class_id=pawn['class_id'],
                    serial=pawn['serial'],interval=data['interval'],action_scale=1,empty_overlay_tracks=True)
                prior=sample;continue
            compared += 1
            resources=sequence.clock.profile['timing_equivalent_resources']
            for event in sequence.clock.idle.events:idle_events[event['tick']]=event
            if tick%64==0:
                io.require(sequence.snapshot(tick=tick,identity=identity)==result,
                           'Knife checkpoint changed the evaluated source state')
                checkpoints+=1
            equal = result['payload'].hex() == sample['native_hex']
            state_equal = result['gameplay_state'] == state['m_iWeaponGameplayAnimState']
            exact += equal; states_exact += state_equal
            if not (equal and state_equal):
                mismatches.append(dict(tick=tick,vector_equal=equal,state_equal=state_equal))
        elif actions and tick not in actions:gaps.append(tick)
        prior = sample
    if idle_control:
        io.require(compared>=1024 and actions and len(idle_events)>=3 and not gaps,
                   'A long source-seeded idle control with at least3cycles is required')
    else:
        io.require(compared > 0 and len(actions) >= 6 and any(a.startswith('primary_') for a in actions.values())
            and any(a.startswith('secondary_') for a in actions.values()),
                   'Both repeated knife intents must be observed')
    io.require(not mismatches, 'Source-built knife timing differs from native: '+str(mismatches[:8]))
    return dict(reference=ref, source=data['source'], weapon=weapon, economy_identity=variant, observed_window=data['window'],
        scored_window=[min(actions),samples[-1]['tick']], ticks=compared,
        full_vectors_exact=exact, gameplay_states_exact=states_exact,
        actions=[dict(tick=t,intent=a) for t,a in sorted(actions.items())],
        timing_equivalent_resources=resources,
        shared_source_sequence=True,read_only_checkpoint_checks=checkpoints,
        idle_control=idle_control,idle_events=list(idle_events.values()),
        gap_ticks=gaps,whole_scored_window_qualified=not gaps,
        native_recipe_bytes_used_as_inputs=False, native_gameplay_state_used_as_input=False,
        source_input_to_net_tick_lag=lag, clip_choice_resolved=False,
        miss_only_control=all(action.endswith('_miss') for action in actions.values()),
        source_knife_damage=damage,frames_saved=0)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('reference','resource-bank','exporter','vrf-library','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--idle-control',action='store_true')
    parser.add_argument('--economy-item',type=int,help='Verify the held model and subclass for this economy control')
    args=parser.parse_args(argv);fresh_directory(args.out)
    bank=ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    result=prove(args.reference,bank,idle_control=args.idle_control,economy_item=args.economy_item)
    sources=('knife_attack_timing_v1.py','source_knife_intents_v1.py',
        'viewmodel_timing_sequence_v1.py','build_viewmodel_draw_timing_v1.py',
        'network_anim_timing_v1.py','source_action_timing_v1.py','source_weapon_timing_sequence_v1.py',
        'gun_timing_clock_v1.py','source_fire_clip_selection_v1.py','source_reload_clip_selection_v1.py',
        'knife_idle_timing_v1.py','weapon_idle_driver_v2.py','grenade_timing_clock_v1.py','c4_timing_clock_v1.py','knife_deploy_timing_v1.py')
    report=dict(schema='source-knife-attack-timing-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in sources],
        resource_bank=bank.receipt(),weapon_idle_driver=driver_profile(),result=result,conversion_qualified=False,promoted=False)
    args.out.mkdir();(args.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('ticks','full_vectors_exact','gameplay_states_exact','actions')}))


if __name__=='__main__':main()
