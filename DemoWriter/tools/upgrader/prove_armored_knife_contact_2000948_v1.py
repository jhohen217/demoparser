"""Compare a compiled economy knife secondary clock with armored native contacts."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .installed_item_models_v1 import item_models
from .knife_attack_timing_v1 import INTENT_STATES, attack_profile, idle_limit
from .knife_idle_timing_v1 import KnifeIdleClock
from .numeric_report_io_v1 import document
from .prove_knife_attack_timing_v1 import control_weapon
from .source_gameplay_timestamp_v1 import state_timestamp
from .source_knife_intents_v1 import knife_intent
from .viewmodel_timing_sequence_v1 import DrawIdleClock


SCORED = 96


def prove(data, bank, item, *, recorded_client=None):
    samples = data['samples']
    if item in (42,59):
        weapon, _ = control_weapon(data,samples,None)
        [expected] = item_models([item])['items']
        [handle] = {s['active_handle'] for s in samples}
        fields = [s['weapon_states'][str(handle)] for s in samples]
        [(observed_item,subclass,model)] = {(r['m_iItemDefinitionIndex'],r['m_nSubclassID'],r['m_hModel']) for r in fields}
        io.require(weapon == expected['name'] and observed_item == item,'Exact stock knife item and model binding required')
        capture_ref,capture = document(data['capture']['path'])
        witnessed = {r['weapon']['model_name'] for r in capture['samples'] if r['active_weapon_wire_handle'] == handle}
        io.require(capture_ref == data['capture'] and witnessed == {expected['model']},
                   'Closed native control must see the installed stock model')
        variant = dict(item=item,model=expected['model'],handle=handle,carrier=item,subclass=subclass,resident_model=model)
    else:
        weapon, variant = control_weapon(data, samples, item, recorded_client=recorded_client)
    identity = data['pawn_identity']
    bound = identity['index'], identity['serial'] & 1023
    handle = str(variant['handle'])
    interval = data['interval']
    root, graph, clips = bank.weapon(weapon)
    profile = attack_profile(graph, clips, attack_id='attack_knife_heavyhit')
    by_tick = {row['tick']: row for row in samples}
    contacts = []
    for event in source_weapon_events.read_events(Path(data['source']['path'])):
        tick, keys = event['tick'], event['keys']
        if event['name'] != 'player_hurt' or tick not in by_tick or keys['weapon'] not in ('knife',weapon.removeprefix('weapon_')):
            continue
        owner = event_projection(keys['attacker_pawn'])
        if (owner['index15'],owner['serial_low10']) == bound and (keys['dmg_health'],keys['dmg_armor']) == (55,4):
            contacts.append(tick)
    io.require(len(contacts) >= 3 and len(set(contacts)) == len(contacts),
               'Three distinct actual 55-health/4-armor contacts required')
    rows = []
    for start in contacts:
        physical = list(range(start,start+SCORED))
        io.require(all(tick in by_tick for tick in [start-1,*physical]), 'Dense exact contact samples required')
        first = by_tick[start]
        initial = first['weapon_states'][handle]
        prior = by_tick[start-1]['weapon_states'][handle]
        server = first['recorded_server_tick']
        io.require(knife_intent(prior,initial,primary_fire=False,server_tick=server,interval=interval)
                   == 'secondary_hit', 'Actual contact lacks an accepted heavy-hit cooldown')
        clock = DrawIdleClock(root,graph,profile['attack'],profile['idle'],profile['state'],profile['transition'],weapon,
                              first_held_tick=start,interval=interval,action_scale=1)
        clock.source_idle_limit = idle_limit(graph,profile['idle'],clock.completion,interval,1)
        state = INTENT_STATES['secondary_hit']
        sequence = KnifeIdleClock(clock,graph,clips,weapon_index=variant['handle']&16383,interval=interval,
                                 action_scale=1,active_state=state,attack=True)
        stamp = state_timestamp('knife','secondary_hit',server_tick=server,interval=interval,fields=initial)
        vector_matches = state_matches = timestamp_matches = 0
        differences = []
        for tick in physical:
            sample = by_tick[tick]
            weapon_state = sample['weapon_states'][handle]
            io.require(sample['active_handle']==variant['handle'] and sample['outgoing_handle'] is None and
                       weapon_state['ownership_role']=='owned' and weapon_state['m_flWeaponActionPlaybackRate']==1,
                       'Held and owned knife must stay exact throughout the contact window')
            packet = sample['recorded_server_tick']
            built = sequence.advance(tick,server_tick=packet)
            if built['gameplay_state'] != state:
                state = built['gameplay_state']
                stamp = state_timestamp('knife',None,server_tick=packet,interval=interval,fields=weapon_state)
            same_vector = built['payload'].hex()==sample['native_hex']
            same_state = state==weapon_state['m_iWeaponGameplayAnimState']
            same_timestamp = stamp==weapon_state['m_flWeaponGameplayAnimStateTimestamp']
            vector_matches += same_vector
            state_matches += same_state
            timestamp_matches += same_timestamp
            if not (same_vector and same_state and same_timestamp) and len(differences)<3:
                differences.append(dict(tick=tick,expected=built['payload'].hex(),actual=sample['native_hex'],
                    expected_state=state,actual_state=weapon_state['m_iWeaponGameplayAnimState'],
                    expected_timestamp=stamp,actual_timestamp=weapon_state['m_flWeaponGameplayAnimStateTimestamp']))
        rows.append(dict(tick=start,scored=SCORED,vector_matches=vector_matches,state_matches=state_matches,
                         timestamp_matches=timestamp_matches,first_differences=differences))
    return dict(weapon=weapon,variant=variant,attack_id='attack_knife_heavyhit',
        attack_seconds=profile['attack']['m_flDuration'],resources=profile['timing_equivalent_resources'],rows=rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('reference','resource-bank','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--item',type=int,required=True)
    args=parser.parse_args()
    ref,data=document(args.reference)
    io.require(data['schema']=='native-viewmodel-switch-reference.v1' and pin_demo(data['source']['path'])==data['source'],
               'Exact native owned recording required')
    _,index=document(args.resource_bank/'bank.json')
    env=index['environment']
    bank=ResourceBank(args.resource_bank,exporter=env['exporter']['path'],
                      vrf_library=Path(env['libraries'][0]['path']).parent)
    result=prove(data,bank,args.item)
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    print(dump(args.out,dict(schema='economy-knife-armored-contact-clock.2000948.v1',
        producer=io.pin(__file__),reference=ref,source=data['source'],resource_bank=bank.receipt(),
        production_qualified=False,frames_saved=0,**result)))
    print([{k:v for k,v in row.items() if k!='first_differences'} for row in result['rows']])
    return 0


if __name__=='__main__':
    raise SystemExit(main())
