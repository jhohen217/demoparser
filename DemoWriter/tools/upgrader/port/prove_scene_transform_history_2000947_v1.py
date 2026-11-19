"""Bind scene-transform history and the native angular setter deadband.

The animation-pose ring is a different variable. Its endpoints must not be
substituted for this history merely because most recorded samples agree.
"""
import json
from pathlib import Path
import struct

from .port_client_static import Image, Porter, cfg, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    image = Image(io.GAME/'csgo/bin/win64/client.dll',
        '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE')
    table, = Porter(image, image).rtti_find(image, 'vtable',
        '.?AV?$CInterpolatedVarProceduralUsingOwnerLerp@UTransformHistory_t@@VCGameSceneNode@@@@', 0, 0)
    io.require(table == 0x1c2ce58 and image.u64(table+0x90)-image.base == 0x9e24f0 and
               image.u64(table+0x38)-image.base == 0x9ebfd0,
               'Exact scene-transform history class and sampler required')
    epsilon_rva = 0x1acccfc
    epsilon = struct.unpack('<f', image.read(epsilon_rva, 4))[0]
    io.require(epsilon == struct.unpack('<f', struct.pack('<f', .001))[0], 'Native setter constant changed')
    functions = []
    for name, entry in (
        ('scene_registration_and_callbacks', 0x9c3ee0),
        ('source_snapshot', 0x9f92f0), ('apply_interpolated_transform', 0xa1b200),
        ('history_value_size', 0x9e24f0), ('interpolation_dispatch', 0x9ebfd0),
        ('interpolation_and_setter', 0x9ebe80), ('history_selection_and_blend', 0x9ec2e0),
        ('history_endpoint_selection', 0x9e2a90), ('two_point_dispatch', 0xa1bf90),
        ('two_point_transform_blend', 0x9eea90), ('three_point_transform_blend', 0x9ee800),
        ('angle_vector_near_equal', 0x9c8730), ('wrapped_angle_near_equal', 0x1738d20),
    ):
        instructions, external = cfg(image, entry)
        functions.append(dict(name=name, entry=entry, external_jumps=external,
                              instructions=[row(image, i) for i in instructions]))
    witnesses = []
    for name, start, end in (
        ('scene_history_member', 0x9c404b, 0x9c405c),
        ('scene_source_local_rotation', 0x9f9356, 0x9f939a),
        ('scene_setter_angle_deadband', 0xa1b6f6, 0xa1b734),
        ('setter_deadband_load', 0xa1b29f, 0xa1b2a8),
        ('scene_history_value_size', 0x9e24f0, 0x9e24f6),
    ):
        instructions = image.linear(start, end)
        io.require(instructions[-1].address-image.base+instructions[-1].size == end,
                   'Exact scene-history witness boundary required')
        witnesses.append(dict(name=name, rva=hex(start), bytes=image.read(start, end-start).hex(),
                              instructions=[row(image, i) for i in instructions]))
    witnesses.append(dict(name='native_angle_deadband', rva=hex(epsilon_rva),
                          bytes=image.read(epsilon_rva, 4).hex()))
    return dict(schema='scene-transform-history-profile.2000947.v1', producer=io.pin(__file__),
        client=io.pin(image.path), vtable=table, interpolator_in_scene=0x68, interpolator_bytes=0x50,
        contexts_in_interpolator=0x20, output_pointer_in_interpolator=0x18,
        owner_in_interpolator=0x48, context_stride=32, context_header_bytes=32,
        history_value_stride=96, source_callback=0x9f92f0, apply_callback=0xa1b200,
        local_rotation_in_scene=0xf0, absolute_rotation_in_scene=0xd4,
        native_angle_setter_deadband=epsilon, epsilon_rva=epsilon_rva,
        witnesses=witnesses, functions=functions, scene_history_replay_qualified=False,
        replaces_animation_pose_endpoints=False, seam_limits_changed=False)


if __name__ == '__main__':
    destination = Path(__file__).parents[1]/'profiles/scene_transform_history_2000947_v1.json'
    with destination.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(destination)))
