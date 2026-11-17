"""Source C4 plant/cancellation edges; deletion is a separate lifetime event."""
import math


def c4_intent(previous,current):
    for state in (previous,current):
        if type(state.get('m_bStartedArming')) is not bool:
            raise ValueError('Explicit source C4 arming operand required')
        value=state.get('m_fArmedTime')
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:
            raise ValueError('Explicit source C4 armed-time operand required')
    before,after=previous['m_bStartedArming'],current['m_bStartedArming']
    if not before and after:
        if current['m_fArmedTime']<=0:raise ValueError('C4 plant has no scheduled armed time')
        return 'c4_plant'
    if before and not after:return 'c4_abort'
    if before and current['m_fArmedTime']!=previous['m_fArmedTime']:
        raise ValueError('An ongoing C4 plant changed its scheduled completion')
    return None


def c4_placement_edge(previous,current):
    """Placement restarts the scalar timestamp without restarting the clip."""
    c4_intent(previous,current)
    for state in(previous,current):
        if type(state.get('m_bBombPlacedAnimation'))is not bool:
            raise ValueError('Explicit source C4 placement operand required')
    before,after=previous['m_bBombPlacedAnimation'],current['m_bBombPlacedAnimation']
    if before and not after and previous['m_bStartedArming']and current['m_bStartedArming']:
        raise ValueError('An ongoing C4 plant cleared its placement flag')
    if not before and after:
        if not(previous['m_bStartedArming']and current['m_bStartedArming']):
            raise ValueError('C4 placement requires an ongoing source plant')
        return True
    return False
