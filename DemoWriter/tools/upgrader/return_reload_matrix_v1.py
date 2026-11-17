"""Calibrate reloads interrupting a gun's resource-derived fire return."""
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .installed_item_models_v1 import weapon_controls
from .source_action_timing_v1 import gun_action_profile


def plan(team,repeats,*,gun):
    io.require(team==2 and type(repeats)is int and 3<=repeats<=4,'Bounded T reload-return control required')
    inventory=weapon_controls([gun,'knife_t'])
    item=next(w for w in inventory['weapons']if w['weapon']==gun)
    io.require(item['gear_slot']=='primary','One primary control gun required')
    bank=ResourceBank(io.SCRATCH/'current-graph-resource-bank-2000943-v1',
        exporter=io.SCRATCH/'nm-timing-builder-2000943-v1/graph-json-build/bin/GraphJson/debug/GraphJson.dll',
        vrf_library=Path('D:/S2DVR_av/vendor/ValveResourceFormat/CLI/bin/Release'))
    _,graph,clips=bank.weapon('weapon_'+gun)
    profile=gun_action_profile(graph,clips,weapon='weapon_'+gun,source_ammo=29)
    fire_duration=profile['shoot']['m_flDuration']-profile['attack_complete_remaining']
    io.require(fire_duration>.1 and profile['return_duration']>.18,'Return interval must contain the three requested controls')
    rows=[]
    for repeat in range(repeats):
        for offset in (.03,.09,.15):
            for role,command,seconds in (
                ('settled',item['select_command'],2),('ammo_supply','givecurrentammo',.25),('fire_press','+attack',.05),
                ('fire_release','-attack',fire_duration+offset-.05),
                ('reload_press','+reload',.05),('reload_release','-reload',3.5)):
                rows.append(dict(repeat=repeat,return_offset=offset,role=role,weapon=gun,model=item['model'],
                    item_def_index=item['item_def_index'],command=command,seconds=seconds))
    return dict(schema='native-return-reload-matrix-plan.v1',inventory=inventory,rows=rows,
        compiled_fire_duration=fire_duration,compiled_return_duration=profile['return_duration'],
        resource_bank=bank.receipt(),reserve_supply='Installed givecurrentammo before each shot; exact source handles and accepted reloads must be audited.',
        source_observed_phase_verification_required=True)
