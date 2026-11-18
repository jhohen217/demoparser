"""Bind actual runtime task-vector and Aim input reads to the current binary."""
import json
from pathlib import Path
import struct

from .port_client_static import Image, Porter, row, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    im = Image(io.GAME/'csgo/bin/win64/client.dll',
               '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D')
    porter = Porter(im, im)
    vtable, = porter.rtti_find(im, 'vtable', '.?AVCNmAimCSTask@@', 0, 0)
    io.require(im.u64(vtable+0x30)-im.base == 0x7032d0, 'Exact Aim deserializer binding required')
    ctx_ref, ctx = io.document(Path(__file__).parents[1]/'profiles/animtask_context_2000946_v2.json')
    skeleton = schema_named(im, 'CSkeletonInstance')
    member = next(f for f in skeleton['fields'] if f['name'] == 'm_modelState')
    io.require(member['offset'] == 0x140 and skeleton['size'] >= 0x45c, 'Bound current skeleton object required')
    spans = []
    for name, start, end in (
        ('task_system_from_graph_instance', 0x12dfc93, 0x12dfc9a),
        ('runtime_vector_append', 0x12f354e, 0x12f3566),
        ('runtime_vector_deserialize_dispatch', 0x12f369e, 0x12f36c9),
        ('aim_float_inputs', 0x7032f1, 0x70332b),
        ('aim_object_allocation_size', 0x6ff8f6, 0x6ff900),
        ('bone_cache_gate', 0xa9617b, 0xa9618e),
        ('bone_cache_completion_mask', 0xa96d2e, 0xa96d3c),
    ):
        instructions = im.linear(start, end)
        io.require(instructions and instructions[-1].address-im.base+instructions[-1].size == end,
                   'Exact complete runtime witness required: '+name)
        spans.append(dict(name=name, rva=hex(start), bytes=im.read(start, end-start).hex(),
                          instructions=[row(im, i) for i in instructions]))
    yaw = next(i for i in im.linear(0x7032f1, 0x70330e) if i.address-im.base == 0x7032f6)
    subtract = im.decode(0x703301)
    scale_rva = yaw.address-im.base+yaw.size+yaw.operands[1].mem.disp
    bias_rva = subtract.address-im.base+subtract.size+subtract.operands[1].mem.disp
    io.require(struct.unpack('<f', im.read(scale_rva, 4))[0] == 180.
               and struct.unpack('<f', im.read(bias_rva, 4))[0] == 90.,
               'Current task angle scale/bias differs')
    return dict(schema='readonly-runtime-aim-task-profile.2000946.v1', producer=io.pin(__file__),
                client=io.pin(im.path), client_image_size=im.size, context_profile=ctx_ref,
                controller_in_body_component=ctx['controller_in_body_component'],
                graph_instance_in_controller=ctx['graph_instance_value_in_controller'],
                task_system_in_graph_instance=0x108, vector_count_offset=0, vector_data_offset=8,
                vector_header_bytes=24, maximum_tasks=64, aim_vtable=vtable,
                aim_deserializer=0x7032d0, aim_block_offset=0x70, aim_block_bytes=44,
                skeleton_model_state=member, skeleton_size=skeleton['size'],
                mutex_offset=0x114, mutex_bytes=12, mask_offset=0x450, mask_bytes=12,
                spans=spans, runtime_task_execution_proved=False,
                bone_completion_timestamp_qualified=False, conversion_qualified=False)


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/runtime_aim_task_2000946_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
