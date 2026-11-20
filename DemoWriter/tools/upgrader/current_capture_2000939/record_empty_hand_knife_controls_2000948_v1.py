"""Record stock and economy knife draws from a local unarmed pawn."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import OwnedReader


ITEMS = (42, 500, 508, 514, 516, 518)
REPEATS = 2


def observe(ob, player):
    for _ in range(12):
        try:
            return ob.actor_once(player['pawn_index'], player['pawn_wire_handle'])
        except ValueError as error:
            if 'changed across paired reads' not in str(error):
                raise
    raise ValueError('Owned knife pose did not settle')


def control(observer, send, read, report, save):
    stock = weapon_controls(['knife'])['weapons'][0]
    variants = {item: weapon_controls(['knife'], knife_variant=item)['weapons'][0] for item in ITEMS[1:]}
    clear = ['ent_fire weapon_' + suffix + ' kill' for suffix in
             ('knife', 'knife_t', 'hkp2000', 'usp_silencer', 'glock')]
    clear += ['ent_fire ' + v['requested_variant']['name'] + ' kill' for v in variants.values()]
    send('mp_give_player_c4 0', *(f'mp_ct_default_{slot} ""' for slot in
         ('primary', 'secondary', 'grenades', 'melee')))
    read(.4)
    send('mp_restartgame 1')
    read(2.3)
    player = observer.local_player()
    report['empty_hand_knife_controls'] = rows = []
    for repeat in range(REPEATS):
        for i, item in enumerate(ITEMS):
            expected = variants.get(item, stock)
            send(*clear, f'setpos {-1940 + i*45} -965 -397', 'setang 80 0 0')
            read(.5)
            if item == 42:
                send('give weapon_knife')
            else:
                send('subclass_create ' + str(item))
                read(.55)
                send('+use', '+forward')
                read(.3)
                send('-use', '-forward', 'slot3')
            read(1.75)
            actor = observe(observer, player)
            model = actor['weapon']['model_name']
            rows.append(dict(item=item, repeat=repeat, player=player, handle=actor['active_weapon_wire_handle'],
                             native_model=model, expected_model=expected['model']))
            save()
            io.require(model == expected['model'], 'Incorrect knife at requested control ' + str(item))
    io.require(len({row['handle'] for row in rows}) == len(rows),
               'Every control must produce a distinct owned weapon generation')


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    return record(['--out', str(args.out), '--weapons', 'knife', '--team', '3'],
                  reader_class=OwnedReader, capture_family='2000948', control_runner=control,
                  adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())
