"""Bind every pose-group copy and the model's bone-array offset selection."""
import json
from pathlib import Path

from .port_client_static import Image, cfg, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    base_ref, base = io.document(Path(__file__).parents[1]/'profiles/task_pose_transfer_2000946_v1.json')
    io.require(base_ref['sha256'] == '910A7E7B7D091F418C1DBE334589ABB6A3ED2F8073232773C920B38FFFE5E67B',
               'Frozen original transfer proof required')
    im = Image(io.GAME/'csgo/bin/win64/client.dll', base['modules'][0]['module']['sha256'])
    functions = []
    for label, entry in (('ordered_group_publication', 0x92a5a0), ('typed_channel_offset', 0x176d3c0)):
        instructions, external = cfg(im, entry)
        io.require(not external, 'Complete bounded group-publication control flow required')
        functions.append(dict(name=label, entry=entry, instructions=[row(im, i) for i in instructions]))
    return dict(schema='task-pose-transfer-profile.2000946.v2', producer=io.pin(__file__),
                original_profile=base_ref, client=io.pin(im.path), functions=functions,
                final_output_group=0x47d8, inline_capacity=10, pose_stride=88,
                pose_state_offset=0x38, model_bone_count_offset=0x178,
                scene_input_descriptor=0x150, scene_working_descriptor=0x180,
                bone_transform_channel_offset=0,
                meaning='Primary pose is copied first; each initialized additional pose then copies all mapped bones. '
                        'Bone channel zero has byte offset zero. No buffer timing or completion fence is inferred.',
                physical_cache_epoch_qualified=False)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/task_pose_transfer_2000946_v2.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
