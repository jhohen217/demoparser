"""Bind task creation, final output and both scene-local pose stages."""
import json
from pathlib import Path

from .port_client_static import Image, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    modules = []
    for name, sha, creator, spans in (
        ('client.dll', '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D', 0x6fce10, [
            ('final_output_group', 0x92a5c2, 0x92a603),
            ('primary_pose_transfer', 0x92a61a, 0x92a639),
            ('skeleton_mapping_lookup', 0x176cc30, 0x176cc71),
            ('mapped_local_copy', 0xab3d93, 0xab3e4a),
            ('input_to_working_copy', 0xa95585, 0xa95598),
            ('working_to_physical_input', 0xa96298, 0xa962b8),
            ('context_factory_dispatch', 0x12e6670, 0x12e66b2),
            ('reflection_creator_dispatch', 0x197d3ba, 0x197d3ef),
            ('aim_creator', 0x6fce10, 0x6fce90),
            ('aim_base_constructor_call', 0x6fe0af, 0x6fe0d1),
            ('aim_vtable_store', 0x6fe11e, 0x6fe128),
            ('base_resets_execute', 0x12f1401, 0x12f1405),
            ('scene_virtual_identity', 0x1c9430, 0x1c9434),
        ]),
        ('server.dll', '49BE21E8C22A1EBC7DA09BAA77568CF69D229EAE0C434C1AEF5E405910D6FDDD', 0x89b650, [
            ('aim_creator', 0x89b650, 0x89b6d0),
            ('aim_base_constructor_call', 0x89c3bf, 0x89c3e1),
            ('aim_vtable_store', 0x89c42e, 0x89c438),
            ('base_resets_execute', 0x11d43b1, 0x11d43b5),
        ]),
    ):
        im = Image(io.GAME/'csgo/bin/win64'/name, sha)
        witnesses = []
        for label, start, end in spans:
            instructions = im.linear(start, end)
            io.require(instructions and instructions[-1].address-im.base+instructions[-1].size == end,
                       'Complete pose-transfer witness required: '+label)
            witnesses.append(dict(name=label, rva=hex(start), bytes=im.read(start, end-start).hex(),
                                  instructions=[row(im, i) for i in instructions]))
        modules.append(dict(name=name, module=io.pin(im.path), aim_creator=creator, witnesses=witnesses))
    return dict(schema='task-pose-transfer-profile.2000946.v1', producer=io.pin(__file__), modules=modules,
                pose_cache_profile=io.pin(Path(__file__).parents[1]/'profiles/task_pose_cache_2000946.json'),
                final_output_group=0x47d8, inline_capacity=10, pose_stride=88,
                scene_input_descriptor=0x150, scene_working_descriptor=0x180,
                model_maps_count=0x440, model_maps_data=0x448, model_map_stride=80,
                task_context_in_controller=0x458, factory_count=0xa0, factory_flags=0xa4,
                factory_data=0xa8, factory_stride=16, aim_type_id=14, creator_in_descriptor=0x68,
                physical_cache_epoch_qualified=False)


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/task_pose_transfer_2000946_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
