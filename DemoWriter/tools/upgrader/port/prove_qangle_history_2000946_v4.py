"""Bind the concrete QAngle three-point entry to the same two-point blend."""
import json
from pathlib import Path

from .port_client_static import Image, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    previous, result = io.document(Path(__file__).parents[1]/'profiles/qangle_history_2000946_v3.json')
    io.require(previous['sha256'] == '2F561B1D2909F4C997763A2F94FF1278EA25B8D1E5D39F19390A7256AC558233',
               'Exact native edge control proof required')
    im = Image(Path(result['client']['path']), result['client']['sha256'])
    result.update(schema='qangle-history-profile.2000946.v4', producer=io.pin(__file__), edge_control_profile=previous)
    for name, start, end in (
        ('three_point_dispatch_argument_flow', 0x8d4853, 0x8d48c5),
        ('concrete_qangle_ignores_third_point', 0x8b7160, 0x8b71c3),
    ):
        ins = im.linear(start, end)
        io.require(ins and ins[-1].address-im.base+ins[-1].size == end, 'Whole QAngle branch witness required')
        result['witnesses'].append(dict(name=name, rva=hex(start), bytes=im.read(start, end-start).hex(),
                                        instructions=[row(im, i) for i in ins]))
    result['qangle_three_point_uses_same_two_endpoints'] = True
    return result


if __name__ == '__main__':
    result = build()
    out = Path(__file__).parents[1]/'profiles/qangle_history_2000946_v4.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
