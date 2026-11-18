"""Find bounded static candidates for the observed physical bone-cache access.

Displacement matches alone do not identify a class or a publication fence.
This only narrows the writer/caller investigation; no DLL is loaded or called.
"""
import argparse
import json
from pathlib import Path
import struct

from capstone import CS_AC_WRITE
from capstone.x86 import X86_OP_MEM, X86_OP_IMM, X86_REG_RIP

from .port_client_static import Image, row, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io


CLIENT_SHA = '39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D'
ANIMATION_SHA = 'C5CEC50FBBB125DAECBC0FB2676B2D0C42CA17BA9F8529765BEB5F3E42E16A17'


def scan(image, displacement):
    text = image.text
    blob = image.blob[text['raw']:text['raw']+text['rsize']]
    marker = struct.pack('<I', displacement)
    at = 0
    fragments = set()
    raw_hits = 0
    while (at := blob.find(marker, at)) >= 0:
        raw_hits += 1
        fragment = image.fragment(text['va']+at)
        if fragment:
            fragments.add(fragment)
        at += 1
    result = []
    skipped = []
    for start, end, unwind in sorted(fragments):
        if end-start > 0x20000:
            skipped.append(dict(start=hex(start), end=hex(end), reason='fragment_byte_bound'))
            continue
        instructions = image.linear(start, end)
        matches = []
        for index, ins in enumerate(instructions):
            operands = [op for op in ins.operands if op.type == X86_OP_MEM
                        and op.mem.base != X86_REG_RIP and op.mem.disp == displacement]
            if not operands:
                continue
            matches.append(dict(instruction=row(image, ins),
                                memory_write=any(op.access & CS_AC_WRITE for op in operands),
                                operand_sizes=[op.size for op in operands],
                                neighborhood=[row(image, i) for i in instructions[max(0, index-3):index+4]]))
        if not matches:
            continue
        strings = {}
        calls = []
        for ins in instructions:
            if ins.mnemonic == 'call' and ins.operands and ins.operands[0].type == X86_OP_IMM:
                calls.append(dict(site=hex(ins.address-image.base), target=hex(ins.operands[0].imm-image.base)))
            for op in ins.operands:
                if op.type == X86_OP_MEM and op.mem.base == X86_REG_RIP:
                    target = ins.address-image.base+ins.size+op.mem.disp
                    value = image.cstr(target, 192)
                    if value and len(value) >= 5:
                        strings[hex(target)] = value
        result.append(dict(fragment_start=hex(start), fragment_end=hex(end),
                           primary_start=hex(image.primary(start)), matches=matches,
                           direct_calls=calls, rip_strings=strings,
                           class_binding_proven=False, publication_fence_proven=False))
    return dict(displacement=hex(displacement), raw_marker_hits=raw_hits,
                containing_fragments=len(fragments), skipped=skipped, candidates=result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase static scan required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    client = Image(io.GAME/'csgo/bin/win64/client.dll', CLIENT_SHA)
    animation = Image(io.GAME/'bin/win64/animationsystem.dll', ANIMATION_SHA)
    skeleton, model = schema_named(client, 'CSkeletonInstance'), schema_named(client, 'CModelState')
    member = next(f for f in skeleton['fields'] if f['name'] == 'm_modelState')
    io.require(member['offset'] == 0x140
               and next(f for f in model['fields'] if f['name'] == 'm_hModel')['offset'] == 0xa0,
               'Exact current skeleton/model-state relation required')
    modules = []
    for image, offset in ((client, 0x1c0), (animation, 0x80)):
        modules.append(dict(module=io.pin(image.path), scan=scan(image, offset)))
    result = dict(schema='bone-cache-static-access-candidates.2000946.v1', producer=io.pin(__file__),
                  static_reader=io.pin(Path(__file__).with_name('port_client_static.py')),
                  skeleton=skeleton, model_state=model,
                  observed_scene_array_offset=0x1c0, model_state_array_offset=0x80, modules=modules,
                  native_execution=False, bone_array_writer_identified=False,
                  bone_completion_timestamp_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), modules=[dict(module=m['module']['path'],
        candidates=len(m['scan']['candidates']), store_candidates=sum(any(r['memory_write'] for r in c['matches'])
                                                                    for c in m['scan']['candidates'])) for m in modules])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
