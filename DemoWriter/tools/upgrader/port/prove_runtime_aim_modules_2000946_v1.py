"""Bind client/server Aim task implementations shared by a listen runtime."""
import json
from pathlib import Path
import struct

from .port_client_static import Image, Porter, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    modules = []
    for path, digest, start, end in (
        (io.GAME/'csgo/bin/win64/client.dll',
         '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D', 0x7032f1, 0x70332b),
        (io.GAME/'csgo/bin/win64/server.dll',
         '49BE21E8C22A1EBC7DA09BAA77568CF69D229EAE0C434C1AEF5E405910D6FDDD', 0x8a1601, 0x8a163b),
    ):
        im = Image(path, digest)
        table, = Porter(im, im).rtti_find(im, 'vtable', '.?AVCNmAimCSTask@@', 0, 0)
        instructions = im.linear(start, end)
        io.require(instructions[-1].address-im.base+instructions[-1].size == end,
                   'Complete task input instructions required')
        scale, bias = instructions[1], instructions[3]
        constants = []
        for ins, expected in ((scale, 180.), (bias, 90.)):
            rva = ins.address-im.base+ins.size+ins.operands[1].mem.disp
            raw = im.read(rva, 4)
            io.require(struct.unpack('<f', raw)[0] == expected, 'Exact angle primitive constants required')
            constants.append(dict(rva=hex(rva), bytes=raw.hex()))
        io.require(instructions[4].op_str == 'dword ptr [rdi + 0x74], xmm0' and
                   instructions[-1].op_str == 'dword ptr [rdi + 0x78], xmm0', 'Exact task angle fields required')
        modules.append(dict(module=io.pin(path), image_size=im.size, aim_vtable=table,
                            aim_deserializer=im.u64(table+0x30)-im.base,
                            spans=[dict(rva=hex(start), bytes=im.read(start, end-start).hex(),
                                        instructions=[row(im, i) for i in instructions])]+constants))
    return dict(schema='runtime-aim-task-modules.2000946.v1', producer=io.pin(__file__), modules=modules,
                execution_or_bone_epoch_qualified=False)


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/runtime_aim_modules_2000946_v1.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
