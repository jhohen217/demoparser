"""Save static recoil-suppression state evidence; never infer missing state as0."""
import argparse
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_recoil_evaluator_port_2000947_v1 import SERVER_SHA
from .port.port_client_static import Image, Porter, cfg, row, schema_named


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('server','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    server_ref = io.pin(args.server)
    image = Image(args.server,SERVER_SHA)
    pawn = schema_named(image,'CCSPlayerPawn')
    io.require([r['offset'] for r in pawn['fields'] if r['name']=='m_pDamageReactServices'] == [0xe60],
               'Exact named pawn DamageReact service required')
    # schema_named deliberately excludes fieldless records. Check this record
    # explicitly instead of weakening the existing named-field parser.
    record = 0x1dfd430
    name = image.cstr(image.u64(record+8)-image.base)
    size,count = struct.unpack('<IH',image.read(record+32,6))
    io.require(name == 'CCSPlayer_DamageReactServices' and size == 104 and count == 0,
               'Exact fieldless current DamageReact schema required')
    porter = Porter(image,image)
    vtables = porter.rtti_find(image,'vtable','.?AVCCSPlayer_DamageReactServices@@',0,0)
    io.require(vtables == [0x190f9f0] and image.u64(vtables[0]+12*8) == image.base+0xa90c00,
               'RTTI-bound DamageReact expiration method required')
    entries = dict(constructor=0xa66180,expiration=0xa90c00,movement_input=0xa96f20,
        pawn_damage_dispatch=0xad4b90,pawn_damage_dispatch_secondary=0xad4be0,
        primary_damage=0xa8dda0,secondary_damage=0xa8dec0,damage_setup=0xa822d0,
        damage_reaction=0xa8ecb0,damage_followup=0xa8fb90,
        positive_damage=0xa8e800,damage_finish=0xa8f730)
    functions,decoded = {},{}
    for label,address in entries.items():
        instructions,external = cfg(image,address)
        functions[label] = dict(entry_rva=hex(address),instructions=[row(image,r) for r in instructions],
                                external_jumps=external,direct_callee_closure_qualified=False)
        decoded.update({r.address-image.base:r for r in instructions})
    expected = {0xa96fa3:'488b81600e0000',0xa96faf:'83785000',
                0xa6619e:'48894350',0xa90c42:'83f81a',0xa90c45:'7e06',
                0xa90c47:'895350',0xa90c4a:'89535c'}
    for address,code in expected.items():
        io.require(address in decoded and decoded[address].bytes.hex()==code,
                   'Exact current suppression/expiration instruction changed')
    mentions = []
    for label,function in functions.items():
        for instruction in function['instructions']:
            if any(' + '+hex(offset)+']' in instruction['operands'] for offset in (0x50,0x5c)):
                if '[rsp ' not in instruction['operands']:
                    mentions.append(dict(function=label,instruction=instruction,
                        operand_base_is_service_qualified=label in ('constructor','expiration')))
    result = dict(schema='damage-react-recoil-suppression-static.2000947.v1',producer=io.pin(__file__),
        static_parser=io.pin(Path(__file__).parent/'port/port_client_static.py'),server=server_ref,
        pawn_schema=pawn,service_schema=dict(name=name,record_rva=hex(record),bytes=size,field_count=count,
            record80_hex=image.read(record,80).hex()),vtable_rva=hex(vtables[0]),
        expiration_slot=12,functions=functions,field_mentions=mentions,
        suppression_field_offset='0x50',suppression_field_read_width_bits=32,
        expiration_tick_field_offset='0x5c',expiration_threshold_ticks=26,
        expiration_comparison='signed(current_world_tick-last_tick)>26 clears both state and timestamp',
        source_semantics_qualified=False,all_writers_found=False,damage_event_mapping_qualified=False,
        graph_generation_clock_qualified=False,native_observation_qualified=False,
        old_build_transfer_qualified=False,conversion_qualified=False)
    io.require(io.pin(args.server)==server_ref and args.out.is_absolute()
               and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Unchanged static input and fresh Dockcase report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),functions=len(functions),field_mentions=len(mentions),
                         source_semantics_qualified=False)))


if __name__ == '__main__':
    main()
