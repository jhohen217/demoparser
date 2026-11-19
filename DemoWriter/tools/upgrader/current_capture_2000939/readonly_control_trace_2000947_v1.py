"""Bounded identity/position hints for normal-console control scheduling.

Uses the already qualified current reader's entity/scene layout. Never reads
bones or claims a command execution tick; the recorded DEM remains decisive.
"""
import math
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, read, string


def snapshot(observer, local):
    before = observer.clock()
    bound = observer.bound_actor(local['pawn_index'], local['pawn_wire_handle'])
    objects = {}
    witnesses = []
    for role in ('pawn', 'weapon'):
        entity = bound[role + '_entity']
        scene = pointer(observer, entity + 0x330)
        io.require(pointer(observer, scene + 0x30) == entity, 'Control trace scene owner differs')
        # Resource-name strings need not have object-pointer alignment.
        name_pointer = number(observer, scene + 0x1e8, 'Q')
        model_name = string(observer, name_pointer)
        raw_origin = read(observer, scene + 0xc8, 12)
        origin = list(struct.unpack('<3f', raw_origin))
        io.require(model_name.endswith('.vmdl') and all(math.isfinite(v) and abs(v) < 100000 for v in origin),
                   'Bounded actual control model and position required')
        objects[role] = dict(model_name=model_name, scene_origin=origin)
        witnesses.append((entity, scene, name_pointer, raw_origin))
    for entity, scene, name_pointer, raw_origin in witnesses:
        io.require(pointer(observer, entity + 0x330) == scene and
                   pointer(observer, scene + 0x30) == entity and
                   number(observer, scene + 0x1e8, 'Q') == name_pointer and
                   read(observer, scene + 0xc8, 12) == raw_origin,
                   'Control trace scene changed during read')
    io.require(observer.bound_actor(local['pawn_index'], local['pawn_wire_handle']) == bound
               and observer.clock() == before, 'Control trace generation/frame changed during read')
    return dict(raw_clock=before, active_weapon_wire_handle=bound['active_weapon_wire_handle'], **objects)
