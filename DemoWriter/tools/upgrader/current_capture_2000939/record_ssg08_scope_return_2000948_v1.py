"""Record held-out SSG 08 scope changes after shots on the owned local server."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader


def capture(observer, send, read, report, save):
    local = report['local_player']
    io.require(observer.modules['client.dll']['sha256'] == CLIENT_SHA and
               report['recording_kind'] == 'sourcetv', 'Current SourceTV control required')
    report['scope_return_controls'] = []

    def tap(command):
        send('+'+command)
        read(.08)
        send('-'+command)

    for delay in (.88, 1.16, 1.46):
        send('slot3')
        read(.9)
        send('slot1')
        read(1.5)
        actor = observer.actor_once(local['pawn_index'],local['pawn_wire_handle'])
        model = actor['weapon']['model_name']
        io.require('ssg08' in model, 'Held SSG 08 required')
        tap('attack2')
        read(.5)
        tap('attack')
        read(delay)
        tap('attack2')
        read(.75)
        report['scope_return_controls'].append(dict(delay_seconds=delay,model=model,
            handle=actor['active_weapon_wire_handle']))
        save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    return record(['--out',str(args.out),'--weapons','ssg08','--team','3'],reader_class=OwnedReader,
                  capture_family='2000948',control_runner=capture,adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())
