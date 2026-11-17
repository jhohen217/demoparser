"""SourceTV calibration inputs for fire/reload/knife-action interruptions."""
from .installed_item_models_v1 import weapon_controls


def plan(team, dwell, repeats, *, gun):
    if team != 2 or not .08 <= dwell <= .4 or type(repeats) is not int or not 3 <= repeats <= 4:
        raise ValueError('Bounded stationary T action-switch calibration required')
    knife = 'knife_t'
    inventory = weapon_controls([gun,'glock',knife,'hegrenade'])
    weapons = {w['weapon']:dict(w) for w in inventory['weapons']}
    if weapons[gun]['gear_slot'] != 'primary': raise ValueError('One primary gun required')
    weapons['hegrenade']['select_command'] = 'slot6'
    cases = [('fire',target) for target in ('gun','knife','grenade')]
    cases += [('reload',target) for target in ('gun','knife')]
    cases += [(action,target) for action in ('knife_primary','knife_secondary') for target in ('gun','grenade')]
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
