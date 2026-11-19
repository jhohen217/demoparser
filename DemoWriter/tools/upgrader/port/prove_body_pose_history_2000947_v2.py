"""Bind the actual entity interpolation arguments; timestamps are not fences."""
import json
from pathlib import Path

from .port_client_static import Image, cfg, row
from ..current_capture_2000938 import destination_dockcase_v1 as io


def build():
    br, base = io.document(Path(__file__).parents[1]/'profiles/body_pose_history_2000947_v1.json')
    io.require(br['sha256'] == '6C726110EBA29F16DC012835B08624F83E3C618025D126B116037E8C9AD47559',
               'Exact concrete pose history proof required')
    er, eye = io.document(Path(__file__).parents[1]/'profiles/procedural_eye_2000947_v1.json')
    im = Image(Path(base['client']['path']), base['client']['sha256'])
    io.require(im.u64(eye['pawn_vtable']+0x3c8)-im.base == 0xaf4780 and
               im.u64(base['vtable']+0x38)-im.base == 0xaa8b90 and
               im.u64(base['vtable']+0x70)-im.base == 0xab7420,
               'Exact pawn and history interpolation virtual dispatch required')
    functions = []
    for name, entry in (('pawn_interpolate', 0xaf4780), ('argument_store_and_history_dispatch', 0xaf4080),
                        ('last_phase_selector_store', 0xab7420), ('history_interpolate', 0xaa8b90),
                        ('interpolate_argument_forwarding', 0xaa8a40), ('history_endpoint_selection', 0xaa3130)):
        ins, ext = cfg(im, entry)
        io.require(not ext, 'Complete interpolation argument control flow required')
        functions.append(dict(name=name, entry=entry, instructions=[row(im, i) for i in ins]))
    return dict(schema='body-pose-history-profile.2000947.v2', producer=io.pin(__file__),
                original_profile=br, pawn_type_profile=er, client=base['client'], functions=functions,
                pawn_vtable=eye['pawn_vtable'], pawn_interpolation_vslot=0x3c8, pawn_interpolate=0xaf4780,
                history_vtable=base['vtable'], history_interpolate_vslot=0x38, history_interpolate=0xaa8b90,
                phase_selector_vslot=0x70, phase_selector_method=0xab7420,
                last_interpolation_times_in_pawn=0x2e8, selector_byte_in_history=0x12,
                selector_bits=3, selector_is_phase_minus_one=True, delay_bypass_argument=0,
                tick_seconds=1/64,
                meaning='The pawn method forwards its actual time to the variable loop; that loop stores it '
                        'at pawn+0x2e8+phase*4, sets the variable selector to phase-1 and invokes its interpolation '
                        'method with delay bypass zero. The stored arguments precede evaluation and are not a '
                        'completion fence; recomputed output must independently agree with the observed cache.')


if __name__ == '__main__':
    out = Path(__file__).parents[1]/'profiles/body_pose_history_2000947_v2.json'
    with out.open('x', encoding='utf8', newline='') as stream:
        json.dump(build(), stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(out)))
