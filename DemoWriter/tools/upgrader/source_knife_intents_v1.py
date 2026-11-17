"""Accepted default-knife inputs from source events and attack cooldowns.

The observed packet may follow the accepted input by up to one tick. Cooldown
bands are disjoint even for subtick input. Unknown damage/scales remain errors;
they must not select a convenient miss. No animation-state or recipe input.
"""
from .build_viewmodel_draw_timing_v1 import f32
import math


def cooldowns(fields):
    return [fields['m_nNext'+side+'AttackTick']+fields.get('m_flNext'+side+'AttackTickRatio',0)
            for side in ('Primary','Secondary')]


def knife_cooldown_without_fire(previous,current,*,server_tick,interval):
    if previous.get('m_fLastShotTime')!=current.get('m_fLastShotTime'):return False
    try:before,after=cooldowns(previous),cooldowns(current)
    except KeyError:return False
    return all(b>a and 0<=(b-server_tick)*interval<=2 for a,b in zip(before,after))


def knife_intent(previous,current,*,primary_fire,server_tick,interval,damage=None):
    if interval!=1/64 or type(primary_fire) is not bool or type(server_tick) is not int:
        raise ValueError('Qualified 64Hz knife source clocks required')
    if not primary_fire and not knife_cooldown_without_fire(previous,current,
            server_tick=server_tick,interval=interval):
        if damage is not None:raise ValueError('Knife damage has no accepted source input')
        return None
    ends=cooldowns(current)
    if abs(ends[0]-ends[1])>1e-4:raise ValueError('Knife primary/secondary cooldowns disagree')
    if primary_fire:
        accepted=f32(current['m_fLastShotTime'])/interval
        quantum=math.ldexp(1,math.frexp(abs(f32(current['m_fLastShotTime'])))[1]-24)
        tolerance=max(1e-5,quantum*1.1)
        if tolerance>=.01:raise ValueError('Knife source shot time precision is insufficient')
        if not current['m_fLastShotTime']>previous.get('m_fLastShotTime',-1):
            raise ValueError('Knife fire event lacks an advancing shot time')
        clock_slop=max(1e-4,quantum/interval)
        if not -clock_slop<=server_tick-accepted<=1+clock_slop:
            raise ValueError('Knife fire event and accepted-input clock disagree')
        duration=(ends[0]-accepted)*interval
        if abs(duration-.4)<tolerance:contact=False
        elif abs(duration-.5)<tolerance:contact=True
        else:raise ValueError('Unknown primary knife cooldown duration')
        if damage is None:return 'primary_hit' if contact else 'primary_miss'
        if not contact:raise ValueError('Knife hit has a miss cooldown')
        if damage==40:return 'primary_hit'
        if damage==90:return 'primary_backstab'
    else:
        age=ends[0]-server_tick
        if 63-1e-4<=age<=64+1e-4:contact=False
        elif 69.4-1e-4<=age<=70.4+1e-4:contact=True
        else:raise ValueError('Unknown eventless knife cooldown band')
        if damage is None:return 'secondary_hit' if contact else 'secondary_miss'
        if not contact:raise ValueError('Knife hit has a miss cooldown')
        if damage==65:return 'secondary_hit'
        if damage==180:return 'secondary_backstab'
    raise ValueError('Knife damage needs source armor/backstab/scale qualification')
