"""Record first knife pickup after a fresh knife-free local round start."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import OwnedReader
from .record_empty_hand_knife_controls_2000948_v1 import ITEMS, REPEATS, observe


def control(observer, send, read, report, save):
    catalog = {item: weapon_controls(['knife'], knife_variant=None if item==42 else item)['weapons'][0]
               for item in ITEMS}
    send('mp_give_player_c4 0', *(f'mp_ct_default_{slot} ""' for slot in
         ('primary', 'secondary', 'grenades', 'melee')))
    read(.3)
    report['empty_hand_knife_controls'] = rows = []
    for repeat in range(REPEATS):
        for i,item in enumerate(ITEMS):
            send('mp_restartgame 1')
            read(2.3)
            player = observer.local_player()
            send(f'setpos {-1940 + i*45} -965 -397','setang 80 0 0')
            read(.35)
            send('subclass_create '+str(item))
            read(.55)
            send('+use','+forward')
            read(.3)
            send('-use','-forward','slot3')
            read(1.75)
            actor = observe(observer,player)
            model = actor['weapon']['model_name']
            expected = catalog[item]['model']
            rows.append(dict(item=item,repeat=repeat,player=player,handle=actor['active_weapon_wire_handle'],
                             native_model=model,expected_model=expected))
            save()
            io.require(model == expected, 'Incorrect knife in fresh round control '+str(item))
    io.require(len({row['handle'] for row in rows})==len(rows),
               'Every fresh round pickup needs a distinct knife generation')


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    return record(['--out',str(args.out),'--weapons','knife','--team','3'],reader_class=OwnedReader,
                  capture_family='2000948',control_runner=control,adapter_source=Path(__file__))


if __name__=='__main__':
    raise SystemExit(main())
