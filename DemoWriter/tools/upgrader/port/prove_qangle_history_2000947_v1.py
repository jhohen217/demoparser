"""Bind the concrete QAngle history ring without calling native sampling."""
import json
from pathlib import Path
import struct

from .port_client_static import Image, Porter, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    im = Image(io.GAME/'csgo/bin/win64/client.dll',
               '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE')
    table, = Porter(im, im).rtti_find(im, 'vtable', '.?AV?$CInterpolatedVar@VQAngle@@@@', 0, 0)
    witnesses = []
    for name, start, end in (
        ('actual_history_context_and_count', 0x8c9a3e, 0x8c9a80),
        ('ring_time_indices', 0xa71077, 0xa710dd),
        ('ring_value_indices', 0xa71301, 0xa71376),
        ('history_delay', 0xa63810, 0xa63840),
    ):
        ins = im.linear(start, end)
        io.require(ins and ins[-1].address-im.base+ins[-1].size == end, 'Exact history witness required: '+name)
        witnesses.append(dict(name=name, rva=hex(start), bytes=im.read(start, end-start).hex(),
                              instructions=[row(im, i) for i in ins]))
    scale = im.decode(0xa71061)
    scale_rva = 0xa71061+scale.size+scale.operands[1].mem.disp
    raw = im.read(scale_rva, 4)
    io.require(struct.unpack('<f', raw)[0] == 1/64, 'Exact current history time scale required')
    witnesses.append(dict(name='time_scale', rva=hex(scale_rva), bytes=raw.hex()))
    return dict(schema='qangle-history-profile.2000947.v1', producer=io.pin(__file__), client=io.pin(im.path),
                vtable=table, interpolator_in_network=0x38, contexts_in_interpolator=0x20,
                mode_context_stride=32, header_bytes=32, packed_in_header=8, delay_in_header=24,
                time_stride=8, value_stride=12, time_scale=1/64, maximum_capacity=63,
                witnesses=witnesses, source_time_correspondence_qualified=False)


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/qangle_history_2000947_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
