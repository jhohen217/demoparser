"""Bind delay bypass and the current native quaternion blend polynomial."""
import json
from pathlib import Path
import struct

from capstone.x86 import X86_OP_MEM, X86_REG_RIP
from .prove_qangle_history_2000946_v1 import build as base
from .port_client_static import Image, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    result = base()
    im = Image(Path(result['client']['path']), result['client']['sha256'])
    for name, start, end in (
        ('delay_bypass_argument', 0x8c9910, 0x8c9923),
        ('history_delay_application', 0x8c9a5b, 0x8c9a6a),
        ('normal_angle_blend_dispatch', 0x8e8430, 0x8e84a6),
        ('current_quaternion_blend', 0x1740140, 0x1740290),
    ):
        ins = im.linear(start, end)
        io.require(ins[-1].address-im.base+ins[-1].size == end, 'Whole native blend witness required: '+name)
        result['witnesses'].append(dict(name=name, rva=hex(start), bytes=im.read(start, end-start).hex(),
                                        instructions=[row(im, i) for i in ins]))
    ins = im.decode(0x8c9913)
    memory = next(o for o in ins.operands if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP)
    result['delay_bypass_global'] = 0x8c9913+ins.size+memory.mem.disp
    constants = {}
    for rva in (0x1740177, 0x1740189, 0x17401a7, 0x17401af, 0x17401c2, 0x17401d6, 0x17401de, 0x17401ea, 0x17401fd):
        ins = im.decode(rva)
        operand = next(o for o in ins.operands if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP)
        target = rva+ins.size+operand.mem.disp
        raw = im.read(target, 4)
        constants[hex(rva)] = struct.unpack('<f', raw)[0]
        result['witnesses'].append(dict(name='blend_constant_'+hex(rva), rva=hex(target), bytes=raw.hex()))
    result.update(schema='qangle-history-profile.2000946.v2', producer=io.pin(__file__),
                  base_profile=io.pin(Path(__file__).parents[1]/'profiles/qangle_history_2000946_v1.json'),
                  base_producer=io.pin(Path(base.__code__.co_filename)), blend_constants=constants)
    return result


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/qangle_history_2000946_v2.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
