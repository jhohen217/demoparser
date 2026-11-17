"""Conservative native-control opening from gameplay clocks only.

Native gameplay-animation states, their timestamps and sync bytes are outputs
to score. They must never select or seed the predictor's opening phase.
"""
import math


def ready_static_opening(state,*,tick,server_tick,interval,entry_tick,draw_duration,
                         idle_duration,settle_duration,shoot_duration,actions):
    required=('m_nDeployTick','m_fLastShotTime','m_nNextPrimaryAttackTick','m_flNextPrimaryAttackTickRatio',
              'm_nNextSecondaryAttackTick','m_flNextSecondaryAttackTickRatio','m_iClip1','m_bInReload')
    if any(k not in state for k in required):raise ValueError('Explicit source deploy/shot/cooldown operands required')
    if (idle_duration!=0 or state['m_bInReload'] is not False or state['m_iClip1']<=0
        or not all(math.isfinite(v)and v>0 for v in (interval,draw_duration,shoot_duration))
        or not math.isfinite(settle_duration)or settle_duration<0):
        raise ValueError('Loaded source gun and compiled static-idle bounds required')
    values=[state[k]for k in required if k not in ('m_bInReload',)]
    if any(type(v)not in (int,float)or not math.isfinite(v)for v in values):raise ValueError('Finite source weapon clocks required')
    if any(not 0<=state['m_flNext'+side+'AttackTickRatio']<1 for side in ('Primary','Secondary')):
        raise ValueError('Normalized source attack ratios required')
    if state['m_nDeployTick']<0 or state['m_fLastShotTime']<0 or entry_tick>tick:
        raise ValueError('Past source deploy/shot history required')
    # Full draw duration plus the largest return and one update deliberately
    # exceeds both completion-event thresholds and the first boundary output.
    draw_age=(server_tick-state['m_nDeployTick'])*interval
    shot_age=server_tick*interval-state['m_fLastShotTime']
    if draw_age<draw_duration+settle_duration+interval or shot_age<shoot_duration+settle_duration+interval:
        raise ValueError('Source gun opening has not settled')
    for side in ('Primary','Secondary'):
        ready=state['m_nNext'+side+'AttackTick']+state['m_flNext'+side+'AttackTickRatio']
        if (server_tick-ready)*interval<settle_duration:raise ValueError('Source gun opening cooldown has not settled')
    if any(entry_tick<=a['tick']<=tick for a in actions):
        raise ValueError('Opening source hold includes a fire/reload requiring a separate phase seed')
    return dict(kind='static_idle',source_tick=tick,deploy_age=draw_age,last_shot_age=shot_age,
        source_gameplay_animation_state_used=False,source_gameplay_animation_timestamp_used=False)
