"""Record exact-build static resource-input and script-filename model paths.

This reads the PE file only. No engine is loaded, called or modified.
"""
import argparse
import json
import re
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port import port_client_static as static


SERVER_SHA = '49BE21E8C22A1EBC7DA09BAA77568CF69D229EAE0C434C1AEF5E405910D6FDDD'


def describe(image):
    name = b'\x00CBaseModelEntity_API::SetModel\x00'
    matches = list(re.finditer(re.escape(name), image.blob))
    io.require(len(matches) == 1, 'One named model API descriptor string required')
    name_rva = image.rva_of_off(matches[0].start()+1)
    refs = static.Porter(image, image).old_abs_refs(name_rva)
    io.require(len(refs) == 1, 'One named static model API descriptor required')
    descriptor = refs[0]
    factory = image.u64(descriptor+0x18)-image.base
    callback = image.u64(descriptor+0x48)-image.base
    io.require(factory == 0xb26ad0 and callback == 0xb24040,
               'Current model API parameter factory/callback binding differs')
    spans = {}
    for name, start in [('resource_parameter_factory', factory), ('resource_input_callback', callback),
                        ('script_filename_wrapper', 0x240b60), ('filename_resource_bridge', 0xb6f690)]:
        fragment = image.fragment(start)
        io.require(fragment is not None and fragment[0] == start, 'Exact complete model function required')
        instructions = image.linear(fragment[0], fragment[1])
        spans[name] = dict(rva=hex(start), bytes=image.read(start, fragment[1]-start).hex(),
            instructions=[dict(rva=hex(i.address-image.base), mnemonic=i.mnemonic, operands=i.op_str,
                               rip_targets=[dict(rva=hex(t), string=image.cstr(t)) for t in static.rip_targets(image, i)])
                          for i in instructions])
    io.require(image.cstr(0x178b488) == '(modelName:string)', 'Named filename script signature differs')
    io.require(image.cstr(0x191c7f8) == 'hModel', 'Named model-resource parameter differs')
    io.require(static.rip_targets(image, image.decode(0x208b44)) == [0x240b60] and
               static.rip_targets(image, image.decode(0x208b50)) == [0x178b408] and
               image.cstr(0x178b408) == 'SetModel', 'Script name/wrapper registration differs')
    def instruction(rva, mnemonic, operands):
        ins = image.decode(rva)
        io.require(ins.mnemonic == mnemonic and ins.op_str == operands,
                   'Model parameter dataflow differs at '+hex(rva))
    instruction(0xb26be5, 'mov', 'edx, 0xe')
    instruction(0xb26c04, 'mov', 'qword ptr [rsp + 0x20], 0x6c646d76')
    instruction(0xb24085, 'call', 'qword ptr [rax + 0x38]')
    instruction(0xb24088, 'cmp', 'rax, 0x6c646d76')
    instruction(0xb24090, 'xor', 'ebx, ebx')
    instruction(0xb2409a, 'call', hex(image.base+0xb6f6d0))
    instruction(0x240d85, 'call', hex(image.base+0xb6f690))
    instruction(0xb6f6ab, 'call', 'qword ptr [rax + 0x60]')
    instruction(0xb6f6b6, 'call', hex(image.base+0xb6f6d0))
    io.require(image.cstr(0x194d158) == 'setmodel' and image.cstr(0x195b008) == 'models/%s.vmdl',
               'Built-in model command name/filename format differs')
    io.require(static.rip_targets(image, image.decode(0xe2059)) == [0xcd9f50] and
               static.rip_targets(image, image.decode(0xe2088)) == [0x194d158] and
               static.rip_targets(image, image.decode(0xcd9f8c)) == [0x195b008],
               'Built-in model command callback/format binding differs')
    instruction(0xcd9f64, 'jg', hex(image.base+0xcd9ffd))
    instruction(0xcd9f60, 'cmp', 'dword ptr [rax + 0x10], 1')
    instruction(0xcd9f7c, 'cmp', 'dword ptr [rdi + 0x438], 2')
    instruction(0xcd9fb3, 'call', hex(image.base+0xb6f690))
    # The unwind metadata splits this callback. Capture its complete ordinary
    # fallthrough path and the guard target through the final return.
    command = image.linear(0xcd9f50, 0xcda003)
    io.require(command[-1].mnemonic == 'ret', 'Complete built-in model command required')
    spans['builtin_filename_command'] = dict(rva='0xcd9f50', bytes=image.read(0xcd9f50, 0xb3).hex(),
        instructions=[dict(rva=hex(i.address-image.base), mnemonic=i.mnemonic, operands=i.op_str,
                           rip_targets=[dict(rva=hex(t), string=image.cstr(t)) for t in static.rip_targets(image, i)])
                      for i in command])
    return dict(named_api_descriptor_rva=hex(descriptor), script_signature='(modelName:string)',
                input_parameter_name='hModel', resource_type_fourcc='vmdl', functions=spans,
                builtin_command=dict(name='setmodel', format='models/%s.vmdl', exact_argc=2,
                                     global_field_single_player_guard=1, filename_bridge='0xb6f690'),
                observed_static_difference='The API input validates an already resolved vmdl resource; a failed type check explicitly zeros it before the common setter. The script method accepts a filename, resolves it through the resource interface and then calls the same setter.',
                inference='Script wrapper presence does not establish availability of a script console command. The separately registered built-in setmodel command resolves a filename through the same bridge, with its own one-player guard and models/%s.vmdl formatting. Native paired-model, motion and recording observations remain separate required evidence.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase static report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    server = io.pin(io.GAME/'csgo/bin/win64/server.dll')
    io.require(server['sha256'] == SERVER_SHA, 'Reviewed current server required')
    result = dict(schema='model-input-paths-static.2000945.v1', producer=io.pin(__file__), server=server,
                  **describe(static.Image(server['path'], SERVER_SHA)), native_calls=0,
                  model_switch_qualified=False, conversion_qualified=False)
    io.require(io.pin(server['path']) == server, 'Server changed during static inspection')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        stream.write(json.dumps(result, indent=2)+'\n')
    print(json.dumps(dict(report=io.pin(args.out), descriptor=result['named_api_descriptor_rva'])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
