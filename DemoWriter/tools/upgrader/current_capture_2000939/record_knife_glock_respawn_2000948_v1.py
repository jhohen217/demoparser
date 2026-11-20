"""Record local SourceTV knife-to-Glock round respawns during a knife attack."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import OwnedReader
from .record_empty_hand_knife_controls_2000948_v1 import observe


def control(observer, send, read, report, save):
    bayonet = weapon_controls(['knife_t'], knife_variant=500)['weapons'][0]
    glock = weapon_controls(['glock'])['weapons'][0]
    send('mp_give_player_c4 0', 'mp_t_default_primary ""',
         'mp_t_default_grenades ""', 'mp_t_default_secondary "weapon_glock"')
    read(.4)
    report['knife_glock_respawns'] = rows = []
    for repeat, lead in enumerate((.65, .77, .86)):
        if repeat:
            send('ent_fire weapon_knife kill', 'ent_fire weapon_knife_t kill',
                 'give weapon_glock', 'slot2', f'setpos {-1940 + 45*repeat} -965 -397', 'setang 80 0 0')
            read(.5)
            send('subclass_create 500')
            read(.6)
            send('+use', '+forward')
            read(.3)
            send('-use', '-forward', 'slot3', 'setang 0 0 0')
            read(1.75)
        player = observer.local_player()
        before = observe(observer, player)
        io.require(before['weapon']['model_name'] == bayonet['model'], 'Outgoing Bayonet is not active')

        send('mp_restartgame 1')
        read(lead)
        send('+attack2')
        try:
            read(.06)
        finally:
            send('-attack2')
        read(1.4)

        next_player = observer.local_player()
        after = observe(observer, next_player)
        rows.append(dict(repeat=repeat, attack_delay=lead, before_player=player, after_player=next_player,
                         outgoing=before['active_weapon_wire_handle'], incoming=after['active_weapon_wire_handle'],
                         outgoing_model=before['weapon']['model_name'], incoming_model=after['weapon']['model_name']))
        save()
        io.require(after['weapon']['model_name'] == glock['model'], 'Respawn did not equip the Glock')
    io.require(len({row['outgoing'] for row in rows} | {row['incoming'] for row in rows}) == 2 * len(rows),
               'Control weapons must be distinct generations')


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    return record(['--out', str(args.out), '--weapons', 'knife_t', '--team', '2', '--knife-variant', '500'],
                  reader_class=OwnedReader, capture_family='2000948', control_runner=control,
                  adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())
