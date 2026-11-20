"""Bind the full-match knife-only spawn to its first evaluated weapon clock."""
from collections import defaultdict
from pathlib import Path

from .build_viewmodel_draw_timing_v1 import f32
from .current_capture_2000938 import destination_dockcase_v1 as io
from .extract_legacy_action_intents_v1 import event_projection
from .weapon_idle_driver_v2 import driver_profile


SPAWN_PROFILE = Path(__file__).with_name('profiles')/'knife_spawn_opening_2000948.json'
SPAWN_EVENTS = ('player_spawn', 'item_equip', 'item_pickup')


def source_spawns(events, signals, intents, supported_items):
    """Return exact opening generations with a witnessed spawn, equip and pickup."""
    if (0 not in signals['checkpoints'] or signals['observed_ticks'][0] not in (1, 2)
            or signals['interval'] != 1/64):
        return {}
    per_user = defaultdict(list)
    for event in events:
        if event['tick'] == 0 and event['name'] in SPAWN_EVENTS:
            per_user[event['keys']['userid']].append(event)
    result = {}
    for opening in intents['opening']:
        actor, witness = opening['actor'], opening['weapon']
        samples = per_user[actor['controller']-1]
        if not witness or tuple(row['name'] for row in samples) != SPAWN_EVENTS:
            continue
        spawn, equip, pickup = (row['keys'] for row in samples)
        item = pickup['defindex']
        if item not in supported_items or equip['item'] != 'knife' or pickup['item'] != 'knife':
            continue
        pawn, generation, handle = actor['pawn_wire'], witness['generation'], witness['handle']
        fields = witness['fields']
        projected = event_projection(spawn['userid_pawn'])
        if not (projected['index15'] == actor['pawn'] and projected['serial_low10'] == (pawn >> 14) & 1023
                and generation['class_name'] == 'CKnife' and generation['tick'] == 0
                and generation['kind'] == 'create' and generation['checkpoint']
                and handle == generation['entity'] | generation['serial'] << 14
                and witness['ownership_verified'] and witness['full_generation_verified']
                and fields.get('m_iItemDefinitionIndex') == item
                and opening['pawn_state'].get('m_hActiveWeapon') == handle):
            continue
        result[pawn] = dict(item=item, handle=handle, spawn_tick=0)
    return result


def legacy_spawn_seed(anchor, state, *, pawn, origin, interval, draw_delay):
    if anchor is None or state['handle'] != anchor['handle']:
        return None
    fields, pawn_state = state['weapon'], state['pawn']
    if not fields or interval != 1/64 or draw_delay != 1:
        return None
    spawn_clock = origin + anchor['spawn_tick']
    old_creation = spawn_clock-1
    if not (pawn_state.get('m_iHealth') == 100 and pawn_state.get('m_lifeState') == 0
            and fields.get('m_iItemDefinitionIndex') == anchor['item']
            and fields.get('m_hOuter') == anchor['handle']
            and pawn in (fields.get('m_hOwnerEntity'),fields.get('m_hParent'))
            and fields.get('m_hSequence') == 0 and fields.get('m_fLastShotTime') == 0
            and fields.get('m_flSeqStartTime') == f32(old_creation*interval)):
        return None
    for side in ('Primary','Secondary'):
        if (fields.get('m_nNext'+side+'AttackTick') != old_creation+64
                or fields.get('m_flNext'+side+'AttackTickRatio') != 0):
            return None
    return dict(anchor, draw_tick=anchor['spawn_tick']+draw_delay, timestamp=f32(spawn_clock*interval),
                original_creation_clock=old_creation)


def opening_profile(bank):
    ref, profile = io.document(SPAWN_PROFILE)
    if (profile['schema'] != 'knife-spawn-opening.2000948.v1'
            or profile['vpk_sha256'] != bank.vpk_ref['sha256']
            or profile['client_sha256'] != driver_profile()['client']['sha256']):
        return ref, None
    return ref, profile
