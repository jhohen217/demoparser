"""Bind the installed high1 Aim cache lookup and prior-pose read gates."""
import argparse
import json
from pathlib import Path
import struct

import capstone
from capstone.x86 import X86_REG_R14

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .port import port_client_static as static


def reachable(instructions, base, start):
    pending = [start]
    seen = set()
    while pending:
        address = pending.pop()
        if address in seen:
            continue
        seen.add(address)
        instruction = instructions[address]
        if instruction.group(capstone.CS_GRP_RET):
            continue
        if instruction.group(capstone.CS_GRP_JUMP):
            pending.append(instruction.operands[0].imm - base)
            if instruction.mnemonic == 'jmp':
                continue
        pending.append(address + instruction.size)
    return seen


def inspect(image):
    table, = static.Porter(image, image).rtti_find(image, 'vtable', '.?AVCNmAimCSTask@@', 0, 0)
    deserialize, execute = 0x7032d0, 0x703f80
    io.require((image.u64(table + 6*8) - image.base, image.u64(table + 2*8) - image.base)
               == (deserialize, execute), 'Named Aim vtable methods changed')
    by_address = {}
    for entry in (deserialize, execute, 0x707370, 0x6ffb40, 0x12f0050, 0x12f00c0, 0x12ef2e0):
        instructions, external = static.cfg(image, entry)
        io.require(not external, 'Bounded callable control flow required')
        by_address.update((instruction.address - image.base, instruction) for instruction in instructions)
    expected = {
        0x70332b: ('call', '0x180707370'),
        0x703333: ('movss', 'dword ptr [rdi + 0x80], xmm0'),
        0x7037c4: ('mov', 'byte ptr [rdi + 0x70], cl'),
        0x7037ec: ('mov', 'byte ptr [rdi + 0x94], al'),
        0x7037f2: ('mov', 'byte ptr [rdi + 0x99], 1'),
        0x7074c4: ('bts', 'eax, 7'),
        0x7074d2: ('cvtdq2ps', 'xmm0, xmm0'),
        0x7040b8: ('cmp', 'byte ptr [rbx + 0x99], 0'),
        0x7040bf: ('je', '0x1807040db'),
        0x7040c1: ('cmp', 'byte ptr [rbx + 0x70], 0x40'),
        0x7040c5: ('jae', '0x1807040d6'),
        0x7040cf: ('call', '0x1812f00c0'),
        0x7040e3: ('call', '0x1812f0050'),
        0x704119: ('je', '0x180704286'),
        0x70411f: ('cmp', 'byte ptr [rbx + 0x94], 0'),
        0x704126: ('jne', '0x180704286'),
        0x70441a: ('mov', 'r9, r14'),
        0x704427: ('call', '0x1806ffb40'),
        0x704448: ('call', '0x1812f0050'),
        0x70444d: ('mov', 'rdx, r15'),
        0x704453: ('call', '0x1812ef2e0'),
        0x12f012c: ('call', '0x1812ef3b0'),
        0x12f0151: ('call', '0x1812ef3b0'),
        0x12f0163: ('mov', 'rax, r9'),
        0x6ffb68: ('mov', 'r14, r9'),
        0x6ffb75: ('movss', 'xmm1, dword ptr [rcx + 0x80]'),
        0x6ffb8c: ('je', '0x1806ffc7f'),
        0x6ffb92: ('cmp', 'byte ptr [rcx + 0x94], 0'),
        0x6ffb99: ('jne', '0x1806ffc7f'),
        0x6ffbaa: ('jae', '0x1806ffd3a'),
        0x6ffbce: ('mov', 'rcx, r14'),
        0x6ffbd1: ('call', '0x1812edad0'),
        0x6ffbf2: ('mov', 'qword ptr [rbp - 0x29], r14'),
        0x6ffd4e: ('mov', 'r14, qword ptr [r11 + 0x28]'),
    }
    for address, pair in expected.items():
        instruction = by_address[address]
        io.require((instruction.mnemonic, instruction.op_str) == pair, f'Cache witness changed at {address:#x}')
    constants = {}
    for address, mnemonic, value in ((0x7074d5, 'divss', 255.), (0x70410c, 'movss', 1.),
                                     (0x6ffb80, 'ucomiss', 1.), (0x6ffb9f, 'movss', .001)):
        instruction = by_address[address]
        target, = static.rip_targets(image, instruction)
        expected_bytes = struct.pack('<f', value)
        io.require(instruction.mnemonic == mnemonic and image.read(target, 4) == expected_bytes,
                   'Cache scalar constant changed')
        constants[hex(address)] = dict(target=hex(target), bytes=expected_bytes.hex(), f32=value)
    main_bypass = reachable(by_address, image.base, 0x704286)
    helper_bypass = reachable(by_address, image.base, 0x6ffc7f)
    io.require(0x704427 in main_bypass and 0x704453 in main_bypass
               and not any(0x70412c <= address < 0x704286 for address in main_bypass),
               'Aim bypass no longer reaches the helper and cache copy')
    uses = [address for address in sorted(helper_bypass)
            if X86_REG_R14 in by_address[address].regs_access()[0]]
    io.require(not uses and 0x6ffd4e in helper_bypass, 'Late bypass can now consume the cache pose')
    uses = [address for address in sorted(reachable(by_address, image.base, 0x6ffb6b))
            if X86_REG_R14 in by_address[address].regs_access()[0]]
    io.require(uses == [0x6ffbce, 0x6ffbf2], 'Unexpected data uses of the cache pose pointer')
    return dict(vtable=hex(table), constants=constants, witnesses=[
        static.row(image, by_address[address]) for address in sorted(expected | {
            0x7074d5: None, 0x70410c: None, 0x6ffb80: None, 0x6ffb9f: None
        })
    ])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--phase-audit', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    phase_ref, phase = document(args.phase_audit)
    io.require(phase['schema'] == 'continuous-aim-input-phase-audit.v1', 'Exact whole-demo phase audit required')
    image = static.Image(io.GAME/'csgo/bin/win64/client.dll',
                         '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE')
    instructions = inspect(image)
    counts = phase['cache_inputs']
    io.require(counts['aim_weight255'] + counts['aim_weight_below255'] == phase['counts']['living'],
               'One Aim task in every living input recipe required')
    io.require(not any(key.startswith(('type0_', 'type6_')) for key in counts), 'Other cache tasks require auditing')
    result = dict(schema='aim-cache-first-publication-static-audit.2000947.v1', producer=io.pin(__file__),
                  client=io.pin(image.path), phase_audit=phase_ref, input_counts=counts, code=instructions,
                  weight255_maps_to_one=True, high1_lookup_can_allocate=True,
                  cached_pose_read_bypassed_at_weight_one_or_hand_flag=True,
                  cache_entry_update_still_reachable=True, native_cold_initialization_qualified=False,
                  checkpoint_and_seek_equivalence_qualified=False, conversion_qualified=False)
    args.out.mkdir()
    path = args.out/'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), input_counts=counts)))


if __name__ == '__main__':
    main()
