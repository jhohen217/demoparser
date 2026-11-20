"""Read the current decoded task list and sample clocks for an owned paused actor."""

import math
import struct

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, read
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_scene_owner_2000948_v1 import object_rtti


# Graph wrapper loads the task system. Reset traverses its count/pointer pair.
# The sampler deserializer writes its matched resource and decoded float.
WITNESSES = (
    (0x12dfcf3, '488b8908010000'),
    (0x12f4e28, '488b59080fb6ea486301488bf9488d34c3'),
    (0x1391aac, '498b86f80100004963ca488b3cc8'),
    (0x1391ae4, '48897570e8b35537ff'),
    (0x1391afc, 'f30f114578'),
    # The header marker advances before the predictable-pawn early exit.
    (0x929316, '89b39006000080bf69050000000f859e010000'),
)
ANIM_SHA = 'C5CEC50FBBB125DAECBC0FB2676B2D0C42CA17BA9F8529765BEB5F3E42E16A17'
SERVER_SHA = '7126C11B3C56FB3237C95238B76FEC4CC6E6B433C06F5818B01F4E3DC56BC7AC'


class TaskReader(OwnedReader):
    ADDITIONAL_MODULES = {
        'animationsystem.dll': (io.GAME/'bin/win64/animationsystem.dll', ANIM_SHA),
        'server.dll': (io.GAME/'csgo/bin/win64/server.dll', SERVER_SHA),
    }


def active_samples(observer, actor, context):
    io.require(observer.modules['client.dll']['sha256'] == CLIENT_SHA and context['two_pass_equal'],
               'Exact current bound task context required')
    for rva, expected in WITNESSES:
        code = bytes.fromhex(expected)
        io.require(read(observer, observer.client + rva, len(code)) == code,
                   f'Loaded active task witness differs at {rva:#x}')
    resource_count = context['resource_vector_candidate']['count']
    modules = [('client.dll', CLIENT_SHA), ('animationsystem.dll', ANIM_SHA), ('server.dll', SERVER_SHA)]
    io.require(1 <= resource_count <= 2048, 'Bounded loaded resource table required')
    predictable_offset = observer.field('C_BaseEntity', 'm_bPredictable')
    io.require(predictable_offset == 0x569, 'Named predictable flag does not bind the recipe gate')

    def take():
        instance = pointer(observer, context['controller'] + 0x450)
        io.require(instance == context['graph_instance'], 'Active task graph instance changed')
        system = pointer(observer, instance + 0x108)
        count, pad, data = struct.unpack('<iIQ', read(observer, system, 16))
        io.require(0 <= count <= 64 and (count == 0 or data >= 0x10000 and data % 8 == 0),
                   'Bounded active task vector required')
        table = struct.unpack(f'<{resource_count}Q', read(observer, context['resource_table'], resource_count * 8))
        entries = []
        for index in range(count):
            task = pointer(observer, data + index * 8)
            vtable = pointer(observer, task)
            matched = [(name, sha) for name, sha in modules if observer.modules[name]['base'] <= vtable <
                       observer.modules[name]['base'] + observer.modules[name]['image_size']]
            if not matched:
                entries.append(dict(index=index, unknown_vtable=vtable))
                continue
            name, sha = matched[0]
            type_name = object_rtti(observer, task, module_name=name, module_sha=sha)['type_name']
            row = dict(index=index, type_name=type_name, module=name)
            if type_name == '.?AVCNmSampleTask@@':
                resource = number(observer, task + 0x70, 'Q')
                phase = number(observer, task + 0x78, 'f')
                io.require(math.isfinite(phase) and 0 <= phase <= 1, 'Bounded native sample phase required')
                row.update(resource_indices=[i for i, ref in enumerate(table) if resource and ref == resource], phase=phase)
            entries.append(row)
        predictable = number(observer, actor['pawn_entity'] + predictable_offset, 'B')
        io.require(predictable in (0, 1), 'Native predictable flag is not boolean')
        return dict(count=count, pad=pad, tasks=entries, pawn_predictable=predictable,
                    header_marker=number(observer, context['controller'] + 0x690, 'i'))

    identity_keys = ('pawn_entity', 'pawn_full_handle', 'active_weapon_full_handle')

    def check_identity():
        bound = observer.bound_actor(actor['index'], actor['source_wire_handle'])
        io.require(all(bound[k] == actor[k] for k in identity_keys), 'Active task actor changed')

    before = observer.clock()
    check_identity()
    first, second = take(), take()
    check_identity()
    io.require(first == second and before == observer.clock() == context['after_clock'],
               'Active task list changed across paired reads')
    return dict(first, two_pass_equal=True, raw_clock=before)
