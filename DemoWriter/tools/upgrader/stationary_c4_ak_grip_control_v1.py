"""Normal-console recording inputs; source readback must qualify the outcome.

The requested view history does not prove body yaw or animation phase. This
control records both sides of an idle-C4 to AK switch without changing engine
memory, graph tasks or converted-demo fields.
"""
import math

from .installed_item_models_v1 import weapon_controls


def plan(team, gun, history, *, repeats=3):
    if team != 2 or gun != 'ak47' or type(repeats) is not int or not 3 <= repeats <= 4:
        raise ValueError('Stationary grip control requires T, AK and three or four repeats')
    if not isinstance(history, (list, tuple)) or len(history) != 4:
        raise ValueError('Initial and final pitch/yaw required')
    for i, value in enumerate(history):
        limit = 89 if i % 2 == 0 else 180
        if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > limit:
            raise ValueError('Bounded finite pitch/yaw required')
    inventory = weapon_controls(['ak47', 'knife_t', 'c4'])
    weapons = {w['weapon']: w for w in inventory['weapons']}
    rows = []
    for repeat in range(repeats):
        # Outgoing age492 ticks matches the old source's observed1281..1773
        # hold. Actual SourceTV timing remains authoritative, not wall time.
        for role, weapon, seconds, command in (
            ('anchor', 'knife_t', 1.6, weapons['knife_t']['select_command']),
            ('view_prime', 'knife_t', 1.0, f'setang {history[0]:.9g} {history[1]:.9g} 0'),
            ('view_final', 'knife_t', 1.0, f'setang {history[2]:.9g} {history[3]:.9g} 0'),
            ('outgoing', 'c4', 492 / 64, weapons['c4']['select_command']),
            ('incoming', 'ak47', 3.5, weapons['ak47']['select_command']),
        ):
            item = weapons[weapon]
            rows.append(dict(repeat=repeat, pair=['c4', 'gun'], role=role, seconds=seconds,
                weapon=weapon, item_def_index=item['item_def_index'], model=item['model'], command=command))
    return dict(schema='stationary-c4-ak-grip-control-plan.v1', inventory=inventory, includes_c4=True,
        requested_view_history=list(history), requested_c4_hold_ticks=492, rows=rows,
        source_tick_and_phase_verification_required=True,
        source_eye_and_body_yaw_verification_required=True,
        limitation='Console view requests are not evidence of matched body yaw, clip phase or original animation history.')
