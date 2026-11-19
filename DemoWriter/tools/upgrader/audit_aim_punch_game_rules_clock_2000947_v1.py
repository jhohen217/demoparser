"""Resolve the world-group-zero tick through the actual CS GameRules vtable."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_native_aim_parameter_writer_2000947_v1 import CLIENT_SHA
from .port.port_client_static import Image, cfg, row, schema_named


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('client', 'out'):
        p.add_argument('--'+name, type=Path, required=True)
    a = p.parse_args(argv)
    ref = io.pin(a.client)
    image = Image(a.client, CLIENT_SHA)
    functions, decoded = {}, {}
    for name, entry in dict(world_tick=0x758760, rules_dispatch=0xb9f1e0, rules_adjust_tick=0xb9d830).items():
        instructions, external = cfg(image, entry)
        io.require(not external, 'Complete direct rules-clock CFG required')
        decoded.update({ins.address-image.base: ins for ins in instructions})
        functions[name] = dict(entry_rva=hex(entry), instruction_count=len(instructions),
            external_jumps=external, instructions=[row(image, ins) for ins in instructions])
    expected = {0x758782:'488b0defe6df01', 0xb9f1ec:'4c8b9810020000',
        0xb9f215:'448b5044', 0xb9d863:'80793800', 0xb9d869:'8b4134',
        0xb9d89d:'2b7e30', 0xb9d8bb:'2b4130'}
    for address, code in expected.items():
        io.require(decoded[address].bytes.hex() == code, 'Exact GameRules clock instruction required')
    vtable, target = 0x1bae608, 0xb9d830
    locator = image.u64(vtable-8)-image.base
    name = image.cstr(image.u32(locator+12)+16)
    io.require(name == '.?AVC_CSGameRules@@' and image.u64(vtable+0x210) == image.base+target,
               'RTTI-bound CS GameRules clock slot required')
    schema = schema_named(image, 'C_GameRules')
    fields = {f['name']: f['offset'] for f in schema['fields']}
    io.require(fields['m_nTotalPausedTicks'] == 0x30 and fields['m_nPauseStartTick'] == 0x34
               and fields['m_bGamePaused'] == 0x38, 'Named GameRules pause fields required')
    io.require(io.pin(a.client) == ref and a.out.is_absolute() and a.out.is_relative_to(io.SCRATCH)
               and not a.out.exists(), 'Unchanged static input and fresh Dockcase output required')
    io.ordinary_path(a.out.parent, (io.SCRATCH,))
    result = dict(schema='aim-punch-game-rules-clock-static.2000947.v1', producer=io.pin(__file__),
        client=ref, functions=functions, rules_schema=schema, rules_global_rva='0x2556e78',
        rules_vtable_rva=hex(vtable), rules_rtti=name, rules_tick_slot='0x210', rules_tick_target=hex(target),
        world_zero_tick='min(global_tick,pause_start) if paused and pause_start>0 else global_tick; subtract total_paused_ticks',
        preserves_global_fraction=True, final_advance_ticks=1, native_readback_qualified=False,
        packet_label_is_native_clock_qualified=False, conversion_qualified=False)
    with a.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(a.out), rules_rtti=name)))


if __name__ == '__main__':
    main()
