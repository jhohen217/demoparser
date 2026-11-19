"""Verify the installed Aim deserializer's explicit legacy-format defaults.

Static evidence only. No game process is opened and no task is executed.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image, Porter, row


CLIENT_SHA = '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase evidence required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    image = Image(io.GAME/'csgo/bin/win64/client.dll', CLIENT_SHA)
    vtable, = Porter(image, image).rtti_find(image, 'vtable', '.?AVCNmAimCSTask@@', 0, 0)
    entry = image.u64(vtable+0x30)-image.base
    io.require(entry == 0x7032d0, 'Exact installed deserializer binding required')
    fragment = image.fragment(entry)
    instructions = image.linear(entry, fragment[1])
    by_rva = {i.address-image.base: i for i in instructions}
    expected = {
        0x7032e7: ('movzx', 'ebp, r9w'),
        0x703368: ('mov', 'esi, 1'),
        0x7034ef: ('cmp', 'bp, si'),
        0x7034f2: ('jge', '0x180703525'),
        0x7034f4: ('movzx', 'eax, byte ptr [rdi + 0x97]'),
        0x7034fb: ('mov', 'byte ptr [rdi + 0x95], al'),
        0x703501: ('mov', 'qword ptr [rdi + 0x8c], 0x3f800000'),
        0x70350c: ('mov', 'byte ptr [rdi + 0x96], cl'),
        0x703512: ('mov', 'byte ptr [rdi + 0x94], 0'),
        0x703519: ('mov', 'byte ptr [rdi + 0x99], sil'),
        0x703520: ('jmp', '0x1807037f9'),
        0x7034e9: ('mov', 'byte ptr [rdi + 0x98], cl'),
        0x703530: ('movss', 'dword ptr [rdi + 0x8c], xmm0'),
        0x70353d: ('movss', 'dword ptr [rdi + 0x90], xmm0'),
        0x7037f2: ('mov', 'byte ptr [rdi + 0x99], 1'),
    }
    for rva, (mnemonic, operands) in expected.items():
        instruction = by_rva.get(rva)
        io.require(instruction is not None and instruction.mnemonic == mnemonic
                   and instruction.op_str == operands, 'Legacy default witness differs: '+hex(rva))
    result = dict(schema='installed-legacy-aim-defaults.2000947.v1', producer=io.pin(__file__),
                  client=io.pin(image.path), rtti_type='.?AVCNmAimCSTask@@', vtable_rva=hex(vtable),
                  deserializer_rva=hex(entry), fragment_end=hex(fragment[1]),
                  whole_deserializer_instructions=[row(image, i) for i in instructions],
                  legacy_defaults=dict(member8c_float=1., member90_float=0.,
                      member95_from='member97', member96_from='member98', member94_bool=False,
                      member99_bool=True),
                  legacy_cache_id_assignment_in_this_branch=False,
                  inferred_cache_id=None, graph_reset_inferred=False,
                  meaning='High-version argument zero follows explicit defaults rather than '
                      'reading recovery, grip transition, previous context, cache ID and hand flag. '
                      'This does not prove that replacing legacy defaults fixes a native seam.',
                  native_execution=False, production_profile_ported=False,
                  source_pose_accuracy_qualified=False, conversion_qualified=False)
    io.require(io.pin(image.path) == result['client'], 'Installed input changed')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2); stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), legacy_defaults=result['legacy_defaults'])))


if __name__ == '__main__':
    main()
