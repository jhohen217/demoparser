"""Bind the unmapped eye-target writer and cached network angle selection."""
import json
from pathlib import Path
import struct

from .port_client_static import Image, Porter, row, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    im = Image(io.GAME/'csgo/bin/win64/client.dll',
               '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D')
    table, = Porter(im, im).rtti_find(im, 'vtable', '.?AVC_CSPlayerPawn@@', 0, 0)
    io.require(im.u64(table+0x570)-im.base == 0xc6bb60, 'Actual pawn eye-angle getter required')
    eye = next(f for f in schema_named(im, 'C_CSPlayerPawn')['fields'] if f['name'] == 'm_angEyeAngles')
    io.require(eye['offset'] == 0x3630, 'Current named network eye angles required')
    witnesses = []
    for name, start, end in (
        ('pawn_uses_network_getter', 0xc6bb60, 0xc6bc5e),
        ('network_qangle_cache', 0x8c98c0, 0x8c99de),
        ('eye_target_native_angle_and_vector', 0xc70c3d, 0xc70cca),
        ('eye_target_store', 0xc70d9a, 0xc70dec),
    ):
        instructions = im.linear(start, end)
        io.require(instructions and instructions[-1].address-im.base+instructions[-1].size == end,
                   'Complete procedural eye witness required: '+name)
        witnesses.append(dict(name=name, rva=hex(start), bytes=im.read(start, end-start).hex(),
                              instructions=[row(im, i) for i in instructions]))
    globals_ = {}
    for name, rva in (('selector', 0xc6bbd5), ('slot', 0xc6bbfb), ('times', 0xc6bc22),
                      ('radius', 0xc70c7c), ('sampler_sentinel', 0x8c98cf)):
        ins = im.decode(rva)
        operand = next(o for o in ins.operands if o.type == 3)
        target = rva+ins.size+operand.mem.disp
        globals_[name] = target
    io.require(struct.unpack('<f', im.read(globals_['radius'], 4))[0] == 1000., 'Exact native eye radius required')
    return dict(schema='procedural-eye-cache-profile.2000946.v1', producer=io.pin(__file__), client=io.pin(im.path),
                pawn_vtable=table, getter=0xc6bb60, eye_field=eye, globals=globals_, witnesses=witnesses,
                network_bytes=128, interpolation_in_network=0x10, cached_angles_in_network=[0x18, 0x24],
                cached_times_in_network=0x30, flags_in_network=0x48, sampling_enabled_in_network=0x70,
                secondary_prediction_flag=0x14c5, radius=1000., bone_epoch_qualified=False)


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/procedural_eye_2000946_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
