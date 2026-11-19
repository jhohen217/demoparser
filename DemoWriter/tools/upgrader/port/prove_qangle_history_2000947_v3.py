"""Bind after-newest hold/extrapolation and Hermite selection controls."""
import json
from pathlib import Path
from capstone.x86 import X86_OP_MEM, X86_REG_RIP

from .port_client_static import Image, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    previous, result = io.document(Path(__file__).parents[1]/'profiles/qangle_history_2000947_v2.json')
    io.require(previous['sha256'] == 'C195D36E132BAD44DDEEC6C281518321FFC97B5361FDBFCAF048FC15F4887D5B',
               'Frozen native delay/blend proof required')
    im = Image(Path(result['client']['path']), result['client']['sha256'])
    result.update(schema='qangle-history-profile.2000947.v3', producer=io.pin(__file__), delay_blend_profile=previous)
    for name, start, end in (
        ('after_newest_fraction_and_flag', 0x8c9e18, 0x8c9e62),
        ('extrapolation_enabled_branch', 0x8d48ca, 0x8d4903),
        ('fallback_normal_blend', 0x8d49e6, 0x8d4a03),
        ('endpoint_blend_copy', 0x8e83f9, 0x8e8443),
        ('hermite_selection', 0x8c9f1e, 0x8c9f2c),
    ):
        ins = im.linear(start, end)
        io.require(ins and ins[-1].address-im.base+ins[-1].size == end, 'Complete history edge witness required: '+name)
        result['witnesses'].append(dict(name=name, rva=hex(start), bytes=im.read(start, end-start).hex(),
                                        instructions=[row(im, i) for i in ins]))
    for name, rva in (('extrapolation_global', 0x8d48eb), ('hermite_global', 0x8c9f22)):
        ins = im.decode(rva)
        operand = next(o for o in ins.operands if o.type == X86_OP_MEM and o.mem.base == X86_REG_RIP)
        result[name] = rva+ins.size+operand.mem.disp
    return result


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/qangle_history_2000947_v3.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
