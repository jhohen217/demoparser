"""Bind the actual AG2 pose interpolator, snapshot callbacks and local copy."""
import json
from pathlib import Path

from .port_client_static import Image, Porter, cfg, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    im = Image(io.GAME/'csgo/bin/win64/client.dll',
               '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D')
    vt, = Porter(im, im).rtti_find(im, 'vtable',
        '.?AV?$CInterpolatedVarProcedural@UInterpolatedAnimGraph2State_t@@@@', 0, 0)
    io.require(vt == 0x1c3c138 and im.u64(vt+0x90)-im.base == 0xaa3030,
               'Exact concrete AG2 state history class required')
    functions = []
    for name, entry in (
        ('history_creation', 0xa9c600), ('scene_callbacks_and_registration', 0xa91970),
        ('source_snapshot', 0xab4020), ('apply_snapshot_to_scene_input', 0xac2940),
        ('history_value_size', 0xaa3030), ('history_select_and_blend', 0xaa9040),
        ('two_point_blend', 0xac39a0), ('model_pose_blend', 0x1777360),
        ('transform_blend', 0x17445d0), ('quaternion_nlerp', 0x1740f30),
    ):
        instructions, external = cfg(im, entry)
        functions.append(dict(name=name, entry=entry, external_jumps=external,
                              instructions=[row(im, i) for i in instructions]))
    return dict(schema='body-pose-history-profile.2000946.v1', producer=io.pin(__file__),
                client=io.pin(im.path), vtable=vt, functions=functions,
                interpolator_in_scene=0x338, contexts_in_interpolator=0x20,
                context_stride=32, context_header_bytes=32, history_value_stride=64,
                output_pointer_in_interpolator=0x18,
                snapshot_source_callback_in_interpolator=0x28,
                snapshot_apply_callback_in_interpolator=0x38,
                snapshot_source_callback=0xab4020, snapshot_apply_callback=0xac2940,
                scene_input_descriptor=0x150, scene_working_descriptor=0x180,
                transform_stride=32, epoch_in_value=0x30,
                interpolation_mode_observed=False, presentation_time_qualified=False,
                meaning='Concrete pose snapshots are latched from scene input and the interpolation setter copies '
                        'the evaluated snapshot back into scene input. Resident task output is a separate buffer.')


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/body_pose_history_2000946_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
