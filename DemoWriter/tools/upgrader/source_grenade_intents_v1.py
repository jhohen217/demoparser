"""Bind grenade inputs from recorded pin and scheduled-throw operands."""
import math


def grenade_intent(previous,current):
    for state in (previous,current):
        if type(state.get('m_bPinPulled')) is not bool:
            raise ValueError('Explicit source grenade pin state required')
        value=state.get('m_fThrowTime')
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:
            raise ValueError('Explicit source grenade throw time required')
    strength=current.get('m_flThrowStrength')
    if type(strength) not in (int,float) or not math.isfinite(strength) or not 0<=strength<=1:
        raise ValueError('Explicit source grenade strength required')
    if current['m_bPinPulled'] and current['m_fThrowTime']>0:
        raise ValueError('Ambiguous source pin and scheduled throw')
    if not previous['m_bPinPulled'] and current['m_bPinPulled']:return 'grenade_charge'
    if current['m_fThrowTime']>0 and previous['m_fThrowTime']<=0:return 'grenade_throw'
    if previous['m_bPinPulled'] and not current['m_bPinPulled']:
        raise ValueError('Grenade pin cancellation needs a qualified intent')
    return None
