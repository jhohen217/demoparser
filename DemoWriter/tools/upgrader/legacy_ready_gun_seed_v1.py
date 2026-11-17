"""Derive a conservative ready-gun opening intent from old source clocks.

This establishes a current static-idle seed, not an original graph-state dump.
Cooldowns and transient ages must all have settled. A pending reload tail or
knife swing is not replaced with idle merely because modern state is absent.
"""
import math


def ready_gun_seed(opening,*,server_tick,interval,max_shoot_duration,max_draw_duration,
                   return_duration,idle_duration,allow_scope=False):
    values=(interval,max_shoot_duration,max_draw_duration,return_duration,idle_duration)
    if (type(server_tick) is not int or server_tick<0 or not all(math.isfinite(v) for v in values)
            or not 0<interval<=.1 or min(max_shoot_duration,max_draw_duration)<=0
            or return_duration<0 or idle_duration!=0 or type(allow_scope)is not bool):
        raise ValueError('Finite compiled transient bounds and static idle required')
    pawn=opening['pawn_state'];weapon=opening.get('weapon')
    if not weapon or not weapon['ownership_verified'] or not weapon['full_generation_verified']:
        raise ValueError('Exact owned opening weapon required')
    fields=weapon['fields']
    if (pawn['m_iHealth']<=0 or pawn['m_lifeState']!=0 or pawn['m_hActiveWeapon']!=weapon['handle']
            or (pawn['m_bIsScoped']and not allow_scope) or pawn['m_bIsLookingAtWeapon'] or pawn['m_bIsHoldingLookAtWeapon']
            or not 0<fields.get('m_iClip1',-1)<65536 or fields.get('m_bInReload') is not False):
        raise ValueError('Opening is not an observed unscoped, non-inspecting loaded gun')
    now=server_tick*interval
    required=('m_fLastShotTime','m_flSeqStartTime','m_nNextPrimaryAttackTick','m_nNextSecondaryAttackTick')
    if any(name not in fields for name in required):raise ValueError('Original opening weapon clocks are missing')
    if not all(math.isfinite(fields[name]) for name in required):raise ValueError('Invalid source weapon clock')
    ratios=[fields.get(name,0) for name in ('m_flNextPrimaryAttackTickRatio','m_flNextSecondaryAttackTickRatio')]
    if not all(math.isfinite(value) and 0<=value<1 for value in ratios):
        raise ValueError('Finite normalized source attack subticks required')
    shot_age=now-fields['m_fLastShotTime'];sequence_age=now-fields['m_flSeqStartTime']
    primary_ready=fields['m_nNextPrimaryAttackTick']+fields.get('m_flNextPrimaryAttackTickRatio',0)
    secondary_ready=fields['m_nNextSecondaryAttackTick']+fields.get('m_flNextSecondaryAttackTickRatio',0)
    if (shot_age<max_shoot_duration+return_duration or sequence_age<max_draw_duration+return_duration
            or (server_tick-primary_ready)*interval<return_duration
            or (server_tick-secondary_ready)*interval<return_duration):
        raise ValueError('An opening shot, sequence or attack cooldown has not settled')
    return dict(kind='legacy_ready_static_idle',inferred_from_original_fields=True,
        original_animation_graph_state_claimed=False,recorded_time=now,last_shot_age=shot_age,
        sequence_age=sequence_age,primary_ready_tick=primary_ready,secondary_ready_tick=secondary_ready,
        compiled_bounds=dict(shoot=max_shoot_duration,draw=max_draw_duration,returning=return_duration),
        gameplay_state=50,normalized_time=0.0)
