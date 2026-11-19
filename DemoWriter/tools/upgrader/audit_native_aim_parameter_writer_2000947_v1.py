"""Save installed-client evidence for the pawn graph's two Aim inputs.

This is a static diagnostic, not a production ABI profile. In particular, a
symbol's constructor store is not the handle of the preceding parameter.
Binding code must connect each symbol to the handle used by the writer.
"""
import argparse
import json
import struct
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image, cfg, row, schema_named


CLIENT_SHA = '9E0FD6AA19A8CB491C45AE5E9CE3D13716892A42C578E0C4911CF9C3FFAA67EE'
ENTRIES = dict(constructor=0x8b8d80, binding=0x8c3400,
               reflect_pawn_state=0x8df860, aim_writer=0x8df290,
               float_parameter_store=0x8455b0, absolute_angles=0x219020,
               angles_to_quaternion=0x1740360, quaternion_product=0x1741680,
               quaternion_to_angles=0x1742120)


def inspect(client):
    image = Image(client, CLIENT_SHA)
    functions = {}
    decoded = {}
    for name, entry in ENTRIES.items():
        instructions, external = cfg(image, entry)
        io.require(not external, 'Complete direct CFG required: '+name)
        decoded.update({ins.address-image.base: ins for ins in instructions})
        functions[name] = dict(entry_rva=hex(entry), instruction_count=len(instructions),
                               external_jumps=external,
                               instructions=[row(image, ins) for ins in instructions])

    # Constructor symbol stores precede the corresponding context/handle.
    # The binder loads the same symbol, resolves its index, and stores it at
    # +0x10. Reading the nearest earlier initialization mislabels these axes.
    expected = {
        0x8b901f: '488983d0040000', 0x8b903d: '488983e8040000',
        0x8c3c49: '488b83d0040000', 0x8c3c7f: '6689bbe0040000',
        0x8c3cab: '488b83e8040000', 0x8c3ce1: '6689bbf8040000',
        0x8df2f6: 'f30f1083d8030000', 0x8df2fe: 'f30f108bd4030000',
        0x8df41f: '0fb797e0040000', 0x8df441: '0fb797f8040000',
        0x8df42b: '4c8d442420', 0x8df44d: '4c8d442424',
        0x8df8da: '488bae30130000', 0x8df9ec: 'e89ff8ffff',
        0x8455f3: 'f30f114918',
    }
    for address, expected_bytes in expected.items():
        io.require(address in decoded and decoded[address].bytes.hex()==expected_bytes,
                   'Pinned parameter dataflow instruction changed: '+hex(address))
    io.require(image.cstr(0x1c0ce20)=='aim_angle_pitch'
               and image.cstr(0x1c0ce30)=='aim_angle_yaw', 'Exact Aim symbols required')
    locator = image.u64(0x1c0bb18)-image.base
    type_name = image.cstr(image.u32(locator+12)+16)
    io.require(type_name=='.?AVCCS2PawnGraphController@@', 'RTTI-bound pawn graph controller required')
    fields = {}
    for name, wanted in (
        ('C_BasePlayerPawn', {'m_pMovementServices'}),
        ('CCSPlayer_MovementServices', {'m_AnimationState'}),
        ('CCSPlayerAnimationState', set()),
    ):
        schema = schema_named(image, name)
        fields[name] = dict(class_record_rva=schema['class_record_rva'], size=schema['size'],
            fields=[field for field in schema['fields'] if field['name'] in wanted])
    io.require(fields['C_BasePlayerPawn']['fields'][0]['offset']==0x1330
        and fields['CCSPlayer_MovementServices']['fields'][0]['offset']==0x310
        and fields['CCSPlayerAnimationState']['size']==0xe0,
        'Exact movement/animation state schema required')
    constants = {hex(address): struct.unpack('<f',image.read(address,4))[0]
                 for address in (0x1ad60dc,0x1ad60a4,0x1ad6018,0x1ac1eb0,0x1ad60b0)}
    io.require(constants['0x1ad60dc']==-180 and constants['0x1ad60a4']==180
               and constants['0x1ad60b0']==360, 'Native angular wrapping constants required')
    return dict(controller_type=type_name, functions=functions, schema_layouts=fields,
        axes=dict(pitch=dict(symbol_rva='0x1c0ce20', symbol_member='0x4d0',
                            context_member='0x4d8', handle_member='0x4e0', value_stack_offset='0x20'),
                  yaw=dict(symbol_rva='0x1c0ce30', symbol_member='0x4e8',
                           context_member='0x4f0', handle_member='0x4f8', value_stack_offset='0x24')),
        input_members=dict(movement_services_pointer='pawn+0x1330',
            animation_state='movement_services+0x310',
            input_angle_component0='movement_services+0x3d8',
            input_angle_component1='movement_services+0x3d4',
            input_angle_component2='constant_zero'),
        wrapping_constants=constants, exact_input_field_semantics_established=False,
        reachable_nonzero_yaw_recording_method_established=False,
        graph_parameters_modified=False, native_process_opened=False,
        thresholds_changed=False, conversion_qualified=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--client', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    ref = io.pin(args.client)
    io.require(ref['sha256']==CLIENT_SHA, 'Installed 2000947 client identity required')
    result = inspect(args.client)
    io.require(io.pin(args.client)==ref, 'Static input changed during diagnostic')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
        and not args.out.exists(), 'Fresh Dockcase diagnostic required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='native-pawn-aim-parameter-writer-diagnostic.v1',
                  producer=io.pin(__file__), client=ref, **result)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2); stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), axes=result['axes'],
        functions={name:value['instruction_count'] for name,value in result['functions'].items()})))


if __name__=='__main__':
    main()
