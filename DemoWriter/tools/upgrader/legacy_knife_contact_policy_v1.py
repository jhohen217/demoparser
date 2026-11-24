"""Qualify exact legacy knife contacts by replaying held native controls."""

from collections import Counter

from .current_capture_2000938.destination_dockcase_v1 import require
from .demo_file_io_v1 import pin_demo
from .installed_item_models_v1 import item_models
from .knife_attack_timing_v1 import attack_profile
from .numeric_report_io_v1 import document
from .prove_knife_attack_timing_v1 import control_weapon
from .prove_primary_knife_attack_2000948_v1 import attack_clock, event_ticks
from .source_gameplay_timestamp_v1 import state_timestamp
from .source_knife_intents_v1 import knife_intent
from .timing_asset_binding_v1 import matches_calibration_assets
from .weapon_idle_driver_v2 import driver_profile


SCHEMA = 'legacy-knife-contact-clock-set.2000948.v1'
CONTACTS = {(34, 3), (21, 1)}
ATTACKS = {'primary_hit': 'attack_knife_lighthit', 'secondary_hit': 'attack_knife_heavyhit'}


def measured_armored_primary(profiles, previous, current, contact, *, primary_fire, server_tick, interval):
    if (not primary_fire or contact not in CONTACTS
            or (current['m_iItemDefinitionIndex'], 'primary_hit', contact) not in profiles):
        return None
    action = knife_intent(previous, current, primary_fire=True, server_tick=server_tick, interval=interval)
    require(action == 'primary_hit', 'Measured armored primary contact requires an exact hit cooldown')
    return action


def score_reference(reference, capture_ref, capture, item, events, bank, *, recorded_client=None):
    samples = reference['samples']
    require(reference['schema'] == 'native-viewmodel-switch-reference.v1' and reference['interval'] == 1/64
            and reference['capture'] == capture_ref and reference['source'] == capture['recorded_demo']
            and 2 <= len(samples) <= 2049, 'Bounded exact 64 Hz knife reference required')
    wire = capture['local_player']['pawn_wire_handle']
    identity = reference['pawn_identity']
    require(identity['index'] == wire & 16383 and identity['serial'] == wire >> 14,
            'Knife control pawn generation differs')
    weapon, _ = control_weapon(reference, samples, None if item in (42, 59) else item,
                               recorded_client=recorded_client)
    [expected] = item_models([item])['items']
    handle = samples[0]['active_handle']
    require(weapon == expected['name'] and any(r['item'] == item and r['handle'] == handle
            and r['model'] == expected['model'] for r in capture['knife_cohort']), 'Exact held model witness required')
    before = samples[0]['tick']
    require(all(r['active_handle'] == handle and r['outgoing_handle'] is None and r['tick'] == before+i
                for i, r in enumerate(samples)), 'One uninterrupted owned knife generation required')
    states = [sample['weapon_states'][str(handle)] for sample in samples]
    require(all(r['ownership_role'] == 'owned' and r['m_flWeaponActionPlaybackRate'] == 1 for r in states),
            'Knife control must preserve ownership and playback rate')
    primary, damage = events
    actions = []
    for i, sample in enumerate(samples[1:], 1):
        tick = sample['tick']
        hit = damage.get(tick)
        intent = knife_intent(states[i-1], states[i], primary_fire=tick in primary,
                              server_tick=sample['recorded_server_tick'], interval=reference['interval'])
        require(hit is None or intent == 'primary_hit' and hit in CONTACTS, 'Unqualified native knife contact')
        if intent is not None:
            require(intent in ATTACKS, 'Knife control includes an unmeasured input context')
            actions.append((i, intent, hit))
    require(actions, 'Knife contact control contains no accepted inputs')
    counts = Counter((intent, hit) for _, intent, hit in actions)
    require(all(count >= 3 for count in counts.values()), 'Three accepted controls per contact case required')
    root, graph, clips = bank.weapon(weapon)
    compiled = {a: attack_profile(graph, clips, attack_id=ATTACKS[a]) for a, _ in counts}
    profiles = {(item, intent, hit): (weapon, root, graph, clips, compiled[intent]) for intent, hit in counts}
    rows = []
    for n, (i, intent, hit) in enumerate(actions):
        following = actions[n+1] if n+1 < len(actions) else None
        previous = actions[n-1] if n else None
        length = 96
        if hit == (34, 3):
            require(following is not None and following[1:] == ('primary_hit', (21, 1))
                    and 31 <= following[0]-i <= 33, 'First armored hit requires its measured repeat')
            length = following[0]-i
        elif hit == (21, 1):
            require(previous is not None and previous[1:] == ('primary_hit', (34, 3))
                    and 31 <= i-previous[0] <= 33, 'Repeated armored hit requires its measured first strike')
        require(i+length <= len(samples) and (following is None or i+length <= following[0]),
                'Incomplete native coverage for the accepted knife input')
        tick = samples[i]['tick']
        clock = attack_clock(root, graph, clips, compiled[intent], weapon, start=tick, handle=handle,
                             interval=reference['interval'], scale=1, intent=intent)
        state = stamp = None
        for k in range(i, i+length):
            packet = samples[k]
            server = packet['recorded_server_tick']
            built = clock.advance(packet['tick'], server_tick=server)
            if built['gameplay_state'] != state:
                state = built['gameplay_state']
                stamp = state_timestamp('knife', intent if k == i else None,
                    server_tick=server, interval=reference['interval'], fields=states[k])
            require(built['payload'].hex() == packet['native_hex'] and state == states[k]['m_iWeaponGameplayAnimState']
                    and stamp == states[k]['m_flWeaponGameplayAnimStateTimestamp'], 'Native knife contact differs')
        rows.append(dict(tick=tick, intent=intent, damage=list(hit) if hit else None, exact_ticks=length))
    return dict(item=item, weapon=weapon, rows=rows), profiles


def replay_contact_set(capture_ref, references, bank, *, client=None):
    actual, capture = document(capture_ref['path'])
    expected_client = driver_profile()['client'] if client is None else client
    require(actual == capture_ref and capture['owned_process_closed'] and capture['runtime_unchanged']
            and capture['process_exit_code'] == capture['frames_saved'] == 0
            and capture['recorded_demo'] == pin_demo(capture['recorded_demo']['path'])
            and capture['modules']['client.dll']['sha256'] == expected_client['sha256'],
            'Closed native knife contact control required')
    wire = capture['local_player']['pawn_wire_handle']
    events = event_ticks(capture['recorded_demo'], (wire & 16383, wire >> 14 & 1023))
    require(0 < len(references) <= 16, 'Bounded contact reference set required')
    rows, profiles = [], {}
    for entry in references:
        ref, reference = document(entry['reference']['path'])
        require(ref == entry['reference'], 'Native contact reference changed')
        result, additions = score_reference(reference, capture_ref, capture, entry['item'], events, bank,
                                            recorded_client=expected_client)
        require(not additions.keys() & profiles.keys(), 'Duplicate measured knife contact case')
        profiles.update(additions)
        rows.append(result)
    return rows, profiles


def measured_contacts(paths, bank, *, asset_binding=None):
    refs, profiles = [], {}
    for path in paths:
        ref, evidence = document(path)
        require(evidence['schema'] == SCHEMA and matches_calibration_assets(evidence['assets'], bank, asset_binding),
                'Knife contact proof needs the measured installed assets')
        client = None if asset_binding is None else asset_binding['original_client']
        rows, additions = replay_contact_set(evidence['capture'], evidence['references'], bank, client=client)
        require(rows == evidence['rows'] and not additions.keys() & profiles.keys(),
                'Native knife contact proof changed or duplicates a context')
        profiles.update(additions)
        refs.append(ref)
    return refs, profiles
