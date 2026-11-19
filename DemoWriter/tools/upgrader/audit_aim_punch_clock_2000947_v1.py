"""Retain conditional clock dataflow for the current native punch evaluator."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .port.port_client_static import Image, cfg, row, schema_named


ENTRIES = dict(selector=0x84eb70, owner_world_group=0xa7b2c0,
               world_clock=0xaa2d30, world_tick=0x758760,
               advance_one_tick=0x15ea580, controller_time=0x93c350,
               timestamp_normalize=0x15e9c20, timestamp_subtract=0x15e9ce0,
               cache_base_timestamp=0x7f5180, seconds_per_tick=0x2a2a30)


def inspect(client):
    image = Image(client, CLIENT_SHA)
    functions, decoded = {}, {}
    for name, entry in ENTRIES.items():
        instructions, external = cfg(image, entry)
        io.require(not external, 'Complete direct clock CFG required: '+name)
        decoded.update({ins.address-image.base: ins for ins in instructions})
        functions[name] = dict(entry_rva=hex(entry), instruction_count=len(instructions),
            external_jumps=external, instructions=[row(image, ins) for ins in instructions])
    expected = {0x84eb8d:'80ba6905000000', 0x84eb94:'0f84ce000000',
        0x84ec70:'e84bc62200', 0x84ec7c:'e8af402500', 0x84ec8b:'e8f0b8d900',
        0xa7b2c0:'488b4138', 0xa7b2c4:'488b4810', 0xa7b2c8:'8b4138',
        0xaa2d4a:'f30f107050', 0xaa2d4f:'e80c5acbff',
        0x758769:'85d2', 0x758774:'8b5044',
        0x15ea580:'8b01', 0x15ea582:'ffc0', 0x15ea584:'8902',
        0x15ea586:'8b4104', 0x15ea589:'894204'}
    for address, code in expected.items():
        io.require(address in decoded and decoded[address].bytes.hex() == code,
                   'Clock instruction changed: '+hex(address))
    entity = schema_named(image, 'C_BaseEntity')
    predictable = next(f for f in entity['fields'] if f['name'] == 'm_bPredictable')
    io.require(predictable['offset'] == 0x569, 'Actual named predictable flag required')
    return dict(functions=functions, predictable_field=predictable,
        global_clock_slot_rva='0x2223ad0', global_tick_offset='0x44', global_fraction_offset='0x50',
        nonpredictable_branch=dict(condition='pawn.m_bPredictable == false',
            returns='world-clock timestamp advanced by one tick, preserving its fraction',
            direct_global_clock_condition='owner world-group id != 0',
            world_group_zero='world manager may supply a different tick; not qualified by global-clock reads'),
        remaining_branches=['predictable pawn/controller clock',
                            'world-group-zero manager-backed world tick'],
        packet_label_equals_clock_tick_qualified=False,
        native_branch_readback_qualified=False, final_punch_evaluation_qualified=False,
        native_process_opened=False, conversion_qualified=False)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('client', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    args = p.parse_args(argv)
    ref = io.pin(args.client)
    result = inspect(args.client)
    io.require(io.pin(args.client) == ref, 'Static clock input changed')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase clock report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='aim-punch-clock-static-diagnostic.2000947.v1',
                  producer=io.pin(__file__), client=ref, **result)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), branch=result['nonpredictable_branch'])))


if __name__ == '__main__':
    main()
