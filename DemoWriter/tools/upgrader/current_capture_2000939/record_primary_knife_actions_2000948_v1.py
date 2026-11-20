"""Record repeatable primary knife contacts or misses on an owned local server."""

import argparse
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_mp9_native_control_2000943_v1 import main as record, runway_commands
from .readonly_pose_2000948_v1 import OwnedReader
from .record_armored_knife_contact_2000948_v1 import target_origin


def setup(observer, send, read, report, save):
    send('mp_free_armor 0')
    read(.3)
    send('mp_free_armor')
    reply = read(.45)
    io.require(any(line.split() == ['mp_free_armor', '=', '0'] for line in reply.splitlines()),
               'Owned local zero armor value was not observed')
    report['contact_armor_console'] = reply.splitlines()
    save()


def attempts(observer, send, read, report, save, *, intent, world):
    report['primary_knife_attempts'] = []
    for _ in range(4):
        send(*runway_commands((-1947, -965, -400, 0)), 'bot_kick', 'slot3')
        read(.55)
        target = None
        if world:
            send('+duck', 'setang 89 0 0')
        elif intent == 'primary_hit':
            send('mp_join_grace_time 9999', 'mp_respawn_on_death_t 1', 'bot_stop 1',
                 'bot_dont_shoot 1', 'bot_add_t')
            read(1.5)
            send('setang 65 0 0')
            read(.2)
            send('bot_place')
            read(.3)
            target = target_origin(observer, observer.local_player())
            x, y, z = target
            send(f'setpos {x+36:g} {y:g} {z+16:g}', 'setang 0 180 0')
        else:
            send('setang -65 0 0')
        read(.55)
        send('+attack')
        try:
            read(.065)
        finally:
            send('-attack')
            if world:
                send('-duck')
        read(1.75)
        report['primary_knife_attempts'].append(dict(intent_requested=intent, target_origin=target, world=world))
        save()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--item', type=int, required=True)
    parser.add_argument('--intent', choices=('primary_hit', 'primary_miss'), required=True)
    parser.add_argument('--world', action='store_true', help='Strike the ground in place of a bot')
    args = parser.parse_args()
    if args.world and args.intent != 'primary_hit':
        parser.error('--world requires primary_hit')

    def control(observer, send, read, report, save):
        return attempts(observer, send, read, report, save, intent=args.intent, world=args.world)

    return record(['--out', str(args.out), '--weapons', 'knife', '--team', '3', '--knife-variant', str(args.item)],
                  reader_class=OwnedReader, capture_family='2000948', prepare_runner=setup,
                  control_runner=control, adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())
