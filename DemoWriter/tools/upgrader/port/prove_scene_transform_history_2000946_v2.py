"""Bind the scene rotation blend to the previously frozen polynomial constants."""
import json
from pathlib import Path
import struct

from .port_client_static import Image, cfg, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    base_ref, base = io.document(Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v1.json')
    angle_ref, angle = io.document(Path(__file__).parents[1]/'profiles/qangle_history_2000946_v4.json')
    image = Image(Path(base['client']['path']), base['client']['sha256'])
    constants = []
    for source, instruction in (
        ('0x1740177', 0x1744644), ('0x1740189', 0x174466b),
        ('0x17401a7', 0x1744689), ('0x17401af', 0x1744691),
        ('0x17401c2', 0x17446a4), ('0x17401d6', 0x17446b9),
        ('0x17401de', 0x17446c1), ('0x17401ea', 0x17446cd), ('0x17401fd', 0x17446e1),
    ):
        decoded = image.decode(instruction)
        target = instruction+decoded.size+decoded.operands[-1].mem.disp
        value = struct.unpack('<f', image.read(target, 4))[0]
        io.require(value == angle['blend_constants'][source], 'Scene blend polynomial differs from bound primitive')
        constants.append(dict(qangle_key=source, instruction=instruction, constant_rva=target, value=value))
    instructions, external = cfg(image, 0x1744640)
    io.require(not external, 'Whole native scene quaternion interpolation required')
    return dict(schema='scene-transform-history-profile.2000946.v2', producer=io.pin(__file__),
        client=base['client'], original_profile=base_ref, qangle_profile=angle_ref,
        constants=constants, blend_constants=angle['blend_constants'],
        functions=[dict(name='scene_transform_quaternion_polynomial', entry=0x1744640,
                        instructions=[row(image, i) for i in instructions])],
        native_angle_setter_deadband=base['native_angle_setter_deadband'],
        two_and_three_point_share_rotation_endpoints=True, full_transform_replay_qualified=False,
        original_source_rotation_accuracy_qualified=False, seam_limits_changed=False)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/scene_transform_history_2000946_v2.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
