"""Unchanged bounded native QAngle history interpolation with current coefficient keys."""
from .native_qangle_blend_2000947_v1 import blend, f32

def prediction(eye, constants):
    history = eye['history']
    if 'delay_bypassed' not in history:
        return dict(classification='delay_bypass_not_observed')
    target = f32(eye['requested_time']-(0 if history['delay_bypassed'] else history['layout']['delay_seconds']))
    points = history['entries']
    pairs = [(new, old) for new, old in zip(points, points[1:])
             if old['seconds'] <= target <= new['seconds'] and old['tick'] < new['tick']]
    if not pairs:
        return dict(classification='outside_bracketed_history', effective_time=target,
                    cached_equals_newest=bool(points) and eye['selected_angles'] == points[0]['angles'])
    new, old = pairs[0]
    alpha = f32(f32(target-old['seconds'])/f32(new['seconds']-old['seconds']))
    expected = blend(old['angles'], new['angles'], alpha, constants)
    errors = [abs((a-b+180) % 360-180) for a, b in zip(expected, eye['selected_angles'])]
    return dict(classification='native_delay_bracketed_blend', effective_time=target,
                older_tick=old['tick'], newer_tick=new['tick'], fraction=alpha, predicted_angles=expected,
                observed_angles=eye['selected_angles'], maximum_angle_error=max(errors))
