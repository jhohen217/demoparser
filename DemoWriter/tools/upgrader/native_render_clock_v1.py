"""Read-only HLAE camera/clock brackets for paused numeric rendering.

A stable demo clock is necessary for a paused comparison. It does not prove
that every animation layer or renderer submission has the same phase.
"""
import math


def observer_script():
    # Keep the console payload short: NetCon wraps long printed JSON lines.
    # m_hPawn selects the local observer; recorded dead-player observers are
    # deliberately excluded from the camera witness.
    return """{
 const c=mirv.getEntityFromSplitScreenPlayer(0);
 if(!c||!c.isValid()||!c.isPlayerController())throw Error('Local controller absent');
 const h=c.getPlayerPawnHandle()>>>0;
 const o=mirv.getEntityFromIndex(mirv.getHandleEntryIndex(h));
 if(!o||!o.isValid()||o.getClientClassName()!=='C_CSObserverPawn')throw Error('Local observer absent');
 mirv.message('CODEX_RENDER_CLOCK '+JSON.stringify({curtime:mirv.getCurTime(),demoTick:mirv.getDemoTick(),localPawn:h,mode:o.getObserverMode(),target:o.getObserverTargetHandle()>>>0})+'\\n');
}
"""


def require_clock(value, tick, mode, target_handle):
    if type(value) is not dict or set(value) != {'curtime', 'demoTick', 'localPawn', 'mode', 'target'}:
        raise ValueError('Exact renderer clock and local observer witness required')
    if type(value['curtime']) not in (int, float) or not math.isfinite(value['curtime']) or value['curtime'] < 0:
        raise ValueError('Finite native time required')
    for key in ('demoTick', 'localPawn', 'mode', 'target'):
        if type(value[key]) is not int:
            raise ValueError('Integral native clock and observer values required')
    if type(tick) is not int or tick < 0 or mode not in (2, 3) or not 0 < target_handle < 0xfffffffe:
        raise ValueError('Explicit source tick, camera and native pawn handle required')
    if value['demoTick'] != tick or value['mode'] != mode or value['target'] != target_handle:
        raise ValueError('Renderer clock or local observer differs from the requested source sample')
    if not 0 < value['localPawn'] < 0xfffffffe:
        raise ValueError('Live local observer pawn handle required')


def require_stable_clock(before, after, tick, mode, target_handle):
    require_clock(before, tick, mode, target_handle)
    require_clock(after, tick, mode, target_handle)
    if before != after:
        raise ValueError('Renderer time or observer changed during the paused capture')
    return dict(before=before, after=after, renderer_clock_stable=True, animation_phase_qualified=False)
