"""Normal-console recording inputs; source readback must qualify the outcome.

The requested view history does not prove body yaw or animation phase. This
control records both sides of an idle-C4 to AK switch without changing engine
memory, graph tasks or converted-demo fields.
"""
import math
import re

from .installed_item_models_v1 import weapon_controls


def verify_yaw_scale(send, read, expected):
    """Read existing user settings; this control never changes them."""
    from .current_capture_2000939.owned_frame_time_2000943_v1 import exchange
    if type(expected) not in (int, float) or not math.isfinite(expected) or not .00001 <= abs(expected) <= 1:
        raise ValueError('Bounded expected mouse yaw scale required')
    text = exchange(send, read, ['m_yaw', 'sensitivity'])
    values = {}
    for name in ('m_yaw', 'sensitivity'):
        found = re.findall(r'(?m)^\s*' + name + r'\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(?:\s|$)', text)
        if len(found) != 1 or not math.isfinite(float(found[0])):
            raise ValueError('One finite mouse input setting required: ' + name)
        values[name] = float(found[0])
    actual = values['m_yaw'] * values['sensitivity']
    if abs(actual - expected) > max(1e-9, abs(expected) * 1e-6):
        raise ValueError('Native mouse yaw scale differs from the requested recording input')
    return dict(values=values, actual_scale=actual, expected_scale=expected, response=text)


def plan(team, gun, history, *, repeats=3, prime_exact=False, view_input='setang', yaw_scale=None):
    if team != 2 or gun != 'ak47' or type(repeats) is not int or not 3 <= repeats <= 4:
        raise ValueError('Stationary grip control requires T, AK and three or four repeats')
    if not isinstance(history, (list, tuple)) or len(history) != 4:
        raise ValueError('Initial and final pitch/yaw required')
    if type(prime_exact) is not bool:
        raise ValueError('Explicit orientation-prime flag required')
    for i, value in enumerate(history):
        limit = 89 if i % 2 == 0 else 180
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > limit:
            raise ValueError('Bounded finite pitch/yaw required')
    if view_input not in ('setang', 'yaw') or (yaw_scale is not None) != (view_input == 'yaw'):
        raise ValueError('Explicit view input and matching yaw scale required')
    final = f'setang {history[2]:.9g} {history[3]:.9g} 0'
    if view_input == 'yaw':
        if (not prime_exact or history[0] != history[2] or type(yaw_scale) not in (int, float)
            or not math.isfinite(yaw_scale) or not .00001 <= abs(yaw_scale) <= 1):
            raise ValueError('Yaw input requires exact initial orientation, equal pitches and bounded mouse scale')
        delta = (history[3] - history[1] + 180) % 360 - 180
        counts = -delta / yaw_scale
        if abs(counts) > 4096:
            raise ValueError('Bounded mouse-equivalent yaw input required')
        final = f'yaw {counts:.12g} 1 1'
    inventory = weapon_controls(['ak47', 'knife_t', 'c4'])
    weapons = {w['weapon']: w for w in inventory['weapons']}
    rows = []
    for repeat in range(repeats):
        # Outgoing age492 ticks matches the old source's observed1281..1773
        # hold. Actual SourceTV timing remains authoritative, not wall time.
        for role, weapon, seconds, command in (
            ('anchor', 'knife_t', 1.6, weapons['knife_t']['select_command']),
            ('view_prime', 'knife_t', 1.0, f'{"setang_exact" if prime_exact else "setang"} {history[0]:.9g} {history[1]:.9g} 0'),
            ('view_final', 'knife_t', 1.0, final),
            ('outgoing', 'c4', 492 / 64, weapons['c4']['select_command']),
            ('incoming', 'ak47', 3.5, weapons['ak47']['select_command']),
        ):
            item = weapons[weapon]
            rows.append(dict(repeat=repeat, pair=['c4', 'gun'], role=role, seconds=seconds,
                weapon=weapon, item_def_index=item['item_def_index'], model=item['model'], command=command))
    return dict(schema='stationary-c4-ak-grip-control-plan.v1', inventory=inventory, includes_c4=True,
        requested_view_history=list(history), requested_c4_hold_ticks=492, rows=rows,
        requested_orientation_prime_exact=prime_exact,
        requested_view_input=view_input, expected_mouse_yaw_scale=yaw_scale,
        source_tick_and_phase_verification_required=True,
        source_eye_and_body_yaw_verification_required=True,
        limitation='Console view requests are not evidence of matched body yaw, clip phase or original animation history.')
