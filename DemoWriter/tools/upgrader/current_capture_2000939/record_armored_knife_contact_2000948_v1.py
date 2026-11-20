"""Record front knife contacts on armored bots in an owned local CS2 session."""

import argparse
from pathlib import Path
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, read as read_bytes, resolve
from .capture_mp9_native_control_2000943_v1 import main as record, runway_commands
from .readonly_pose_2000948_v1 import CHUNKS, OwnedReader


def setup(observer, send, read, report, save):
    send('mp_free_armor 2')
    read(.3)
    send('mp_free_armor')
    reply = read(.45)
    io.require(any(line.split() == ['mp_free_armor', '=', '2'] for line in reply.splitlines()),
               'Owned local armor value was not observed')
    report['contact_armor_console'] = reply.splitlines()
    save()


def target_origin(observer, local):
    profile = observer.runtime_profile()
    chunks = pointer(observer, observer.client + CHUNKS)
    chunk = pointer(observer, chunks)
    player_pawn = observer.field('CCSPlayerController', 'm_hPlayerPawn')
    health = observer.field('C_BaseEntity', 'm_iHealth')
    life = observer.field('C_BaseEntity', 'm_lifeState')
    scene_node = observer.field('C_BaseEntity', 'm_pGameSceneNode')
    origin = observer.field('CGameSceneNode', 'm_vecAbsOrigin')
    result = []
    for index in range(1, 65):
        record = chunk + 112 * index
        controller = number(observer, record, 'Q')
        if not controller or pointer(observer, controller) != observer.client + profile['controller_vtable_rva']:
            continue
        handle = number(observer, controller + player_pawn, 'I')
        if handle == local['pawn_full_handle'] or not 0 < handle < 0xfffffffe:
            continue
        pawn, _ = resolve(observer, chunks, handle)
        if number(observer, pawn+life, 'B') == 0 and number(observer, pawn+health, 'i') > 0:
            scene = pointer(observer, pawn+scene_node)
            io.require(pointer(observer,scene+0x30) == pawn, 'Contact scene owner differs')
            result.append(struct.unpack('<3f', read_bytes(observer, scene+origin, 12)))
    io.require(len(result) == 1, 'One live non-local target required')
    return result[0]


def contacts(observer, send, read, report, save):
    report['armored_contact_attempts'] = []
    for command in ('attack', 'attack2', 'attack2', 'attack2'):
        send(*runway_commands((-1947,-965,-400,0)), 'bot_kick', 'mp_join_grace_time 9999',
             'mp_respawn_on_death_t 1', 'bot_stop 1', 'bot_dont_shoot 1', 'bot_add_t')
        read(1.5)
        send('setang 65 0 0')
        read(.2)
        send('bot_place')
        read(.3)
        local = observer.local_player()
        x,y,z = target_origin(observer,local)
        send(f'setpos {x+36:g} {y:g} {z+16:g}', 'setang 0 180 0', 'slot3')
        read(.55)
        send('+'+command)
        read(.065)
        send('-'+command)
        read(1.65)
        report['armored_contact_attempts'].append(dict(input=command,target_origin=[x,y,z]))
        save()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--item', type=int, choices=(500, 516, 518), required=True)
    args = parser.parse_args()
    return record(['--out', str(args.out), '--weapons', 'knife', '--team', '3', '--knife-variant', str(args.item)],
                  reader_class=OwnedReader, capture_family='2000948', prepare_runner=setup,
                  control_runner=contacts, adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())
