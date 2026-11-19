"""Trace the installed recoil evaluator without executing or loading it.

This proves local dataflow and saves its complete direct control-flow graphs.
It does not port the integration, resolve all callees or equate a packet label
with the native recoil clock. In particular, do not add twice the base angle
directly to every packet's eye angle.
"""
import argparse
import json
import struct
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .port.port_client_static import Image, cfg, row, rip_targets, schema_named


ENTRIES = dict(pawn_dispatch=0x8c8d30, service_getter=0x84e9c0,
               clock_selector=0x84eb70, evaluate=0x849bc0, sum_vectors=0x8475d0,
               initialize_cache=0x8495d0, same_timestamp=0x847550,
               scale_vector=0x828960, timestamp_to_float=0x822ba0)
MEMBERS = dict(m_predictableBaseTick=0x48, m_predictableBaseTickInterpAmount=0x4c,
               m_predictableBaseAngle=0x50, m_predictableBaseAngleVel=0x5c,
               m_unpredictableBaseTick=0xa0, m_unpredictableBaseAngle=0xa4)


def inspect(client):
    image = Image(client, CLIENT_SHA)
    functions, decoded = {}, {}
    for name, entry in ENTRIES.items():
        instructions, external = cfg(image, entry)
        io.require(not external, 'Complete direct CFG required: '+name)
        decoded.update({ins.address-image.base: ins for ins in instructions})
        functions[name] = dict(entry_rva=hex(entry), instruction_count=len(instructions),
            external_jumps=external, instructions=[row(image, ins) for ins in instructions])
    movement, external = cfg(image, 0x8a2080)
    decoded.update({ins.address-image.base: ins for ins in movement})
    io.require(external == ['indirect@0x8a2368'], 'Expected unresolved movement switch changed')
    required = {
        0x8a2127: '41b001', 0x8a212a: 'e8016c0200',
        0x8c8d36: '488b8998150000', 0x8c8d40: 'e87b5cf8ff',
        0x84e9d7: '410fb6f0', 0x84e9e2: 'e889010000',
        0x84e9e7: 'f30f105f4c', 0x84e9ec: '4c8d4f5c',
        0x84e9f0: '448b4748', 0x84e9f4: '4c8d5750',
        0x84e9f8: '4088742438', 0x84e9fd: '488d4f68',
        0x84ea18: 'e8a3b1ffff', 0x84ea30: '488d8fb0000000',
        0x84ea37: '448b87a0000000', 0x84ea41: '4088742438',
        0x84ea4a: '488d87a4000000', 0x84ea6b: 'e850b1ffff',
        0x84ea7d: 'e84e8bffff',
        0x84a4c7: '80bd1801000000', 0x84a4d1: '7428',
        0x84a4dc: 'f30f58c0', 0x84a4e0: 'f30f58c9',
        0x84a4ed: 'f30f58c0',
    }
    for address, expected in required.items():
        io.require(address in decoded and decoded[address].bytes.hex() == expected,
                   'Exact recoil dataflow instruction changed: '+hex(address))
    schema = schema_named(image, 'CCSPlayer_AimPunchServices')
    io.require(schema['size'] == 0xe8 and {f['name']: f['offset'] for f in schema['fields']} == MEMBERS,
               'Exact native AimPunchServices layout required')
    constants = {hex(address): dict(bytes=image.read(address, 4).hex(),
        float32=struct.unpack('<f', image.read(address, 4))[0])
        for address in (0x1ac6d18, 0x1c04bf8, 0x1c04bd4, 0x1adc580,
                        0x1ac1ed4, 0x1ac1ea4, 0x1c04bfc, 0x1c04bcc, 0x1accd00)}
    import_slots = {target for ins in decoded.values() if ins.mnemonic == 'call'
                    for target in rip_targets(image, ins)}
    image.pe.parse_data_directories(directories=[1])
    imports = {symbol.address-image.base:
               dict(dll=entry.dll.decode(), name=symbol.name.decode() if symbol.name else None,
                    ordinal=symbol.ordinal)
               for entry in getattr(image.pe, 'DIRECTORY_ENTRY_IMPORT', []) for symbol in entry.imports}
    calls = [dict(slot_rva=hex(slot), **imports.get(slot, dict(unresolved=True)))
             for slot in sorted(import_slots)]
    return dict(functions=functions, service_schema=schema,
        movement_callsite=[row(image, decoded[address]) for address in sorted(decoded)
                           if 0x8a2118 <= address <= 0x8a214a],
        unresolved_movement_switch=external, numeric_constants=constants, indirect_call_imports=calls,
        proven_dataflow=dict(movement_passes_true=True,
            getter_forwards_same_flag_to_both_evaluations=True,
            nonzero_flag_doubles_all_three_evaluated_components=True,
            predictable_and_unpredictable_results_are_added=True,
            predictable_cache='AimPunchServices+0x68', unpredictable_cache='AimPunchServices+0xb0'),
        remaining_dependencies=['native clock selection and its downstream callees',
            'time-dependent cache integration, decay, velocity, quaternion interpolation and cutoff',
            'source-build recoil semantics and source-to-current clock binding'],
        packet_label_is_evaluation_tick_qualified=False,
        direct_base_angle_addition_qualified=False, evaluator_numerically_ported=False,
        complete_call_graph_qualified=False, native_process_opened=False, conversion_qualified=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('client', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    ref = io.pin(args.client)
    result = inspect(args.client)
    io.require(io.pin(args.client) == ref, 'Static client changed')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase static output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='aim-punch-evaluator-static-diagnostic.2000947.v1',
                  producer=io.pin(__file__), client=ref, **result)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),
        functions={name: data['instruction_count'] for name, data in result['functions'].items()},
        indirect_call_imports=result['indirect_call_imports'])))


if __name__ == '__main__':
    main()
