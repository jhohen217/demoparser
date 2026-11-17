"""Native calibration plan covering demanded graph-family draw interruptions.

These are recording inputs, not conversion rules. The retained SourceTV data
must independently confirm the actual items, draw phases and switch ticks.
"""
from .installed_item_models_v1 import weapon_controls


PAIRS = (('gun','gun'), ('gun','grenade'), ('gun','c4'),
         ('grenade','gun'), ('grenade','knife'), ('grenade','grenade'),
         ('c4','gun'), ('c4','grenade'), ('knife','grenade'))


def plan(team, dwell, repeats, *, include_c4=False, gun='ak47',phase='draw'):
    if (team not in (2,3) or not .08 <= dwell <= .4 or type(repeats) is not int or not 3 <= repeats <= 4
        or phase not in('draw','return','idle')):
        raise ValueError('Bounded draw-switch calibration requires three or four repeats')
    knife = 'knife_t' if team == 2 else 'knife'
    inventory = weapon_controls([gun,'glock',knife,'hegrenade','flashbang']+(['c4'] if include_c4 else []))
    weapons = {w['weapon']:dict(w) for w in inventory['weapons']}
    if weapons[gun]['gear_slot'] != 'primary': raise ValueError('One primary gun representative required')
    # slot4 cycles grenades. Dedicated selections are provisional until the
    # actual current-build source timeline verifies every requested item.
    weapons['hegrenade']['select_command'] = 'slot6'
    weapons['flashbang']['select_command'] = 'slot7'
    representative = dict(gun=gun,grenade='hegrenade',knife=knife,c4='c4')
    rows = []
    for repeat in range(repeats):
        for outgoing, incoming in PAIRS:
            if not include_c4 and 'c4' in (outgoing,incoming): continue
            old = representative[outgoing]
            new = ('glock' if incoming == outgoing == 'gun' else
                   'flashbang' if incoming == outgoing == 'grenade' else representative[incoming])
            anchor = 'glock' if outgoing == 'knife' else knife
            outgoing_seconds=dwell if phase=='draw' else .04 if phase=='return' else 2.5
            for role, name, seconds in (('anchor',anchor,1.6),('outgoing',old,outgoing_seconds),('incoming',new,1.3)):
                rows.append(dict(repeat=repeat, pair=[outgoing,incoming], role=role,
                    seconds=seconds, weapon=name, item_def_index=weapons[name]['item_def_index'],
                    model=weapons[name]['model'], command=weapons[name]['select_command']))
    result=dict(schema='native-draw-switch-matrix-plan.v1',inventory=inventory,
        includes_c4=include_c4,
        dedicated_grenade_slots_require_source_verification=True, rows=rows,
        source_tick_and_phase_verification_required=True)
    if phase!='draw':result['outgoing_phase']=phase
    return result
