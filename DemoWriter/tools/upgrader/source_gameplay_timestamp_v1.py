"""Native-qualified gameplay-state time from source clocks, not demo output."""
import math

from .build_viewmodel_draw_timing_v1 import f32


def legacy_reload_start(fields, previous, *, server_tick, interval, rule):
    """Invert a historical reload lock when both packet clocks corroborate it."""
    if (rule is None or interval != 1/64 or fields.get('m_iItemDefinitionIndex') != rule['item']
            or fields.get('m_bInReload') is not True or previous.get('m_bInReload') is not False):
        return None
    lock = []
    for side in ('Primary', 'Secondary'):
        tick = fields.get('m_nNext'+side+'AttackTick')
        ratio = fields.get('m_flNext'+side+'AttackTickRatio')
        if type(tick) is not int or type(ratio) not in (int, float) or not 0 <= ratio < 1:
            return None
        lock.append(tick+f32(ratio))
    raw_sequence = fields.get('m_flSeqStartTime')
    if abs(lock[0]-lock[1]) > 1e-5 or type(raw_sequence) not in (int, float) or not math.isfinite(raw_sequence):
        return None
    sequence = f32(raw_sequence)
    candidate = f32(lock[0]*interval-f32(rule['reload_lock_seconds']))
    step = math.ldexp(1, math.frexp(abs(sequence))[1]-24)
    if (sequence <= 0 or abs(sequence-candidate) > step
            or not f32((server_tick-1)*interval) <= candidate <= f32((server_tick+1)*interval)):
        return None
    return candidate


def state_timestamp(kind,action,*,server_tick,interval,fields,action_data=None,deploy=False,previous_server_tick=None):
    if type(server_tick)is not int or server_tick<0 or not math.isfinite(interval)or not 0<interval<=.1:
        raise ValueError('Exact source server clock required for gameplay timestamp')
    if deploy and 'm_nDeployTick'in fields:
        value=fields['m_nDeployTick']
        if type(value)is not int or not 0<=value<=server_tick:raise ValueError('Past source deploy tick required')
        return f32(value*interval)
    if deploy:
        # AG1 sources do not carry the modern deploy tick. Their observed
        # active-handle edge defines the new template's start; old attack
        # cooldowns may remain stale during freeze-time inventory changes.
        return f32(server_tick*interval)
    if kind=='grenade'and action=='grenade_charge':
        if (type(previous_server_tick)is not int or previous_server_tick!=server_tick-1
            or previous_server_tick<0 or fields.get('m_bPinPulled')is not True
            or fields.get('m_fThrowTime')!=0):
            raise ValueError('Dense previous source clock and accepted grenade pin edge required')
        # The pin edge is published on the next server snapshot. Native
        # strong/soft/lob controls retain the preceding input clock.
        return f32(previous_server_tick*interval)
    if kind=='grenade'and action=='grenade_throw':
        throw=fields.get('m_fThrowTime')
        if (fields.get('m_bPinPulled')is not False or type(throw)not in(int,float)
            or not math.isfinite(throw)or throw<=0):
            raise ValueError('Recorded scheduled grenade throw required')
        # Native controls qualify the common 0.1s input-to-launch delay.
        # Invert the source deadline, including soft throws with no shot time.
        value=f32(f32(throw)-f32(.1))
        if not f32((server_tick-1)*interval)<=value<=f32((server_tick+1)*interval):
            raise ValueError('Source grenade throw clock differs from qualified launch delay')
        return value
    if kind=='c4'and action=='c4_place':
        if fields.get('m_bBombPlacedAnimation')is not True or fields.get('m_bStartedArming')is not True:
            raise ValueError('Recorded ongoing C4 placement required')
        return f32(server_tick*interval)
    if not deploy and (kind=='gun'and action=='fire' or kind=='knife'and action in('primary_miss','primary_hit','primary_backstab')):
        shot=fields.get('m_fLastShotTime')
        if type(shot)not in(int,float)or not math.isfinite(shot)or not 0<f32(shot)<=f32((server_tick+1)*interval):
            raise ValueError('Recorded source shot time required for fire-state timestamp')
        return f32(shot)
    if kind=='knife'and action in('secondary_miss','secondary_hit','secondary_backstab'):
        duration=1.0 if action=='secondary_miss'else 1.1
        ends=[]
        for side in('Primary','Secondary'):
            tick=fields.get('m_nNext'+side+'AttackTick');ratio=fields.get('m_flNext'+side+'AttackTickRatio')
            if type(tick)is not int or type(ratio)not in(int,float)or not math.isfinite(ratio)or not 0<=ratio<1:
                raise ValueError('Typed source knife attack cooldowns required')
            ends.append(tick+f32(ratio))
        if abs(ends[0]-ends[1])>1e-4:raise ValueError('Knife attack cooldowns disagree')
        value=f32(ends[0]*interval-f32(duration))
        if not f32((server_tick-1)*interval)<=value<=f32((server_tick+1)*interval):
            raise ValueError('Knife source accepted-input clock differs from the qualified cooldown')
        return value
    if kind=='gun'and action=='reload':
        duration=(action_data or {}).get('m_flDisallowAttackAfterReloadStartDuration')
        tick=fields.get('m_nNextPrimaryAttackTick');ratio=fields.get('m_flNextPrimaryAttackTickRatio')
        if (type(duration)not in(int,float)or not math.isfinite(duration)or duration<=0
            or type(tick)is not int or type(ratio)not in(int,float)or not math.isfinite(ratio)or not 0<=ratio<1):
            raise ValueError('Typed source action cooldown and installed lock duration required')
        # Keep the tick+ratio time in double precision until the final f32
        # timestamp. Rounding the summed end time first loses the subtick.
        value=f32((tick+f32(ratio))*interval-f32(duration))
        if not f32((server_tick-1)*interval)<=value<=f32((server_tick+1)*interval):
            raise ValueError('Source action clock differs from installed duration; separate source-build data required')
        return value
    if kind=='gun'and action=='scope':
        duration=(action_data or {}).get('scope_cooldown_seconds')
        tick=fields.get('m_nNextSecondaryAttackTick');ratio=fields.get('m_flNextSecondaryAttackTickRatio')
        if (type(duration)not in(int,float)or not math.isfinite(duration)or duration<=0
            or type(tick)is not int or type(ratio)not in(int,float)or not math.isfinite(ratio)or not 0<=ratio<1):
            raise ValueError('Calibrated source scope cooldown required')
        value=f32((tick+f32(ratio))*interval-f32(duration))
        if not f32((server_tick-1)*interval)<=value<=f32((server_tick+1)*interval):
            raise ValueError('Source scope clock differs from calibrated cooldown')
        return value
    return f32(server_tick*interval)
