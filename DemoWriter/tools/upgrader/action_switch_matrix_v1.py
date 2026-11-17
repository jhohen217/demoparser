"""SourceTV calibration inputs for fire/reload/knife-action interruptions."""
from .installed_item_models_v1 import weapon_controls


CASE_NAMES=tuple(action+':'+target for action,targets in(
    ('fire',('gun','knife','grenade')),('reload',('gun','knife','grenade')),
    ('knife_primary',('gun','grenade')),('knife_secondary',('gun','grenade')))for target in targets)


def plan(team, dwell, repeats, *, gun, requested_cases=None):
    if team != 2 or not .08 <= dwell <= .4 or type(repeats) is not int or not 3 <= repeats <= 4:
        raise ValueError('Bounded stationary T action-switch calibration required')
    knife = 'knife_t'
    inventory = weapon_controls([gun,'glock',knife,'hegrenade'])
    weapons = {w['weapon']:dict(w) for w in inventory['weapons']}
    if weapons[gun]['gear_slot'] != 'primary': raise ValueError('One primary gun required')
    weapons['hegrenade']['select_command'] = 'slot6'
    if requested_cases is not None and (not isinstance(requested_cases,(list,tuple)) or not requested_cases
        or any(name not in CASE_NAMES for name in requested_cases)or len(set(requested_cases))!=len(requested_cases)):
        raise ValueError('Unique supported action-switch cases required')
    cases=[tuple(name.split(':'))for name in CASE_NAMES if requested_cases is None or name in requested_cases]
    rows = []
    for repeat in range(repeats):
        for action,target in cases:
            melee = action.startswith('knife_')
            outgoing = knife if melee else gun
            incoming = (gun if melee else 'glock') if target == 'gun' else knife if target == 'knife' else 'hegrenade'
            anchor = 'glock' if melee else knife
            def add(role,weapon,command,seconds):
                rows.append(dict(repeat=repeat,action=action,pair=['knife' if melee else 'gun',target],role=role,
                    weapon=weapon,model=weapons[weapon]['model'],item_def_index=weapons[weapon]['item_def_index'],
                    command=command,seconds=seconds))
            add('anchor',anchor,weapons[anchor]['select_command'],1.8)
            add('settled',outgoing,weapons[outgoing]['select_command'],1.8)
            if action == 'reload':
                add('prepare_shot',outgoing,'+attack',.05)
                add('prepare_settle',outgoing,'-attack',2.2)
            command = '+reload' if action == 'reload' else '+attack2' if action == 'knife_secondary' else '+attack'
            add('action_press',outgoing,command,.05)
            add('action_release',outgoing,'-'+command[1:],dwell)
            add('incoming',incoming,weapons[incoming]['select_command'],1.6)
    return dict(schema='native-action-switch-matrix-plan.v1',inventory=inventory,rows=rows,
        expected_action_cases=[dict(action=a,incoming=b) for a,b in cases],
        source_tick_phase_and_intent_verification_required=True,includes_c4=False)
