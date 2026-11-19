"""Check the complete client/server evaluator instruction mapping and constants.

The old Capstone normalizer leaves BLENDVPS's RIP displacement unmasked. The
one differing instruction is checked separately. Its runtime fallback operands
are uninitialized image storage and remain unqualified; the port refuses that
branch. A short signature is a locator only, never equivalence evidence.
"""
import argparse
import json
import struct
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .port.port_client_static import Image, cfg, norm, row, rip_targets, schema_named
from .recoil_evaluator_values_2000947_v1 import COEFFICIENTS


SERVER_SHA = '4983C4C6C4B2CC1BA30EB94CC58BC88E92F8AD542A7C42CAD6803522A38AED16'
COEFFICIENT_RVAS = dict(a=0x1b10818, b=0x1b10810, c=0x1b10800, d=0x1b10808,
                        e=0x1b10814, f=0x1b10804, g=0x1b1080c)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('client', 'server', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    args = p.parse_args(argv)
    cr, sr = io.pin(args.client), io.pin(args.server)
    client, server = Image(args.client, CLIENT_SHA), Image(args.server, SERVER_SHA)
    left, le = cfg(client, 0x849bc0)
    right, re = cfg(server, 0xa390e0)
    io.require(not le and not re and len(left) == len(right) == 534, 'Complete paired evaluator CFGs required')
    mapping, special, coefficients = [], [], {}
    instruction_map = {a.address: b.address for a, b in zip(left, right, strict=True)}
    for a, b in zip(left, right, strict=True):
        ar, br = row(client, a), row(server, b)
        if norm(client, a) != norm(server, b):
            io.require(a.mnemonic == b.mnemonic == 'blendvps'
                       and a.bytes[:5] == b.bytes[:5] == bytes.fromhex('660f381415'),
                       'Only the explicitly checked BLENDVPS displacement may differ')
            at, bt = rip_targets(client, a), rip_targets(server, b)
            io.require(len(at) == len(bt) == 1 and client.off(at[0]) is None and server.off(bt[0]) is None,
                       'Explicit runtime-only fallback operands required')
            special.append(dict(client=ar, server=br, client_operand_rva=hex(at[0]), server_operand_rva=hex(bt[0]),
                runtime_operand_contents_qualified=False, port_refuses_zero_normalization=True))
        if a.mnemonic.startswith('j'):
            ta = client.base+int(ar['target_rva'], 16)
            tb = server.base+int(br['target_rva'], 16)
            io.require(instruction_map.get(ta) == tb, 'Every internal branch must map to the same instruction ordinal')
        for key, address in COEFFICIENT_RVAS.items():
            if address in rip_targets(client, a):
                targets = rip_targets(server, b)
                io.require(len(targets) == 1 and client.read(address, 4) == server.read(targets[0], 4),
                           'Corresponding client/server blend coefficient bytes required')
                value = struct.unpack('<f', client.read(address, 4))[0]
                io.require(value == COEFFICIENTS[key], 'Ported coefficient differs from native code')
                coefficients[key] = dict(value=value, client_rva=hex(address), server_rva=hex(targets[0]))
        mapping.append(dict(client=ar, server=br))
    io.require(len(special) == 1 and set(coefficients) == set(COEFFICIENT_RVAS),
               'Complete explicit instruction exception and coefficient coverage required')
    functions = {}
    for name, address in dict(server_getter=0xa3d380, server_pawn_dispatch=0xabf760,
        server_world_clock=0xc9ee50, server_world_tick=0x921aa0, server_owner_world=0xc7f740,
        server_advance_one_tick=0x13aa200, server_movement_input=0xa96f20).items():
        instructions, external = cfg(server, address)
        io.require(not external or name == 'server_movement_input' and external == ['indirect@0xa9722b'],
                   'Unexpected server clock/dataflow control flow')
        functions[name] = dict(entry_rva=hex(address), instructions=[row(server, ins) for ins in instructions],
                               external_jumps=external)
    all_server = {int(ins['rva'], 16): ins for f in functions.values() for ins in f['instructions']}
    for address, code in {0xa3d39a:'e8a1232400', 0xa3d3a9:'e8a21a2600', 0xa3d3be:'e83dce9600',
        0x13aa202:'ffc0', 0xa96ff2:'41b001', 0xa96ff5:'e866870200',
        0xabf766:'488b89500e0000', 0xabf770:'e80bdcf7ff'}.items():
        io.require(all_server[address]['bytes'] == code, 'Exact server recoil clock/caller instruction required')
    schema = schema_named(server, 'CCSPlayer_AimPunchServices')
    io.require(schema['size'] == 232, 'Current server recoil service schema required')
    io.require(io.pin(args.client) == cr and io.pin(args.server) == sr, 'Static evaluator inputs changed')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase port diagnostic required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='current-recoil-evaluator-port-static.2000947.v1', producer=io.pin(__file__),
        client=cr, server=sr, model=io.pin(Path(__file__).with_name('recoil_evaluator_values_2000947_v1.py')),
        paired_instruction_count=534, paired_instruction_mapping=mapping, explicitly_checked_exceptions=special,
        coefficients=coefficients, server_functions=functions, server_service_schema=schema,
        server_getter_advances_world_tick_by_one=True, movement_scale_flag_true=True,
        unknown_damage_react_bypass='pawn+0xe60 service,member+0x50 nonzero selects zero punch;source semantics not qualified',
        complete_numeric_callee_closure_qualified=False, packet_clock_is_server_generation_tick_qualified=False,
        zero_normalization_fallback_operand_qualified=False,
        trig_bit_exactness_qualified=False, source_pose_or_recipe_generation_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), paired_instruction_count=534, coefficients=coefficients)))


if __name__ == '__main__':
    main()
