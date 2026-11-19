"""Compare complete retained pose CFGs and derive instruction/target mappings.

Stored instructions are decoded again; signatures mask only native relative
branches and RIP displacements. All mismatches remain explicit. No process
access, executable loading, profile rewriting or native admission.
"""
import argparse
import collections
import json
from pathlib import Path

from .port_client_static import Image, Porter, cfg, mask_of, md, row
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v2 import document


def decode_retained(instructions, base):
    decoded = []
    for record in instructions:
        raw = bytes.fromhex(record['bytes'])
        at = int(record['rva'], 0)
        found = list(md.disasm(raw, base+at))
        io.require(len(found) == 1 and found[0].size == len(raw), 'One complete retained instruction required')
        decoded.append(found[0])
    return decoded


def normalized(instruction):
    return bytes(0 if masked else byte for byte, masked in zip(instruction.bytes, mask_of(instruction)))


def prefix_signature(instructions, maximum=128):
    raw, mask = bytearray(), []
    end = instructions[0].address
    for instruction in instructions:
        if instruction.address != end or len(raw) >= maximum:
            break
        raw.extend(instruction.bytes)
        mask.extend(mask_of(instruction))
        end += instruction.size
    return bytes(raw), mask


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--triage', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    tr, triage = document(args.triage)
    io.require(triage['schema'] == 'pose-profile-static-triage.2000947.v1', 'Exact target triage required')
    modules, profiles = triage['installed_modules'], []
    for ref in triage['retained_profiles']:
        ref2, value = io.document(ref['path'])
        io.require(ref2 == ref, 'Retained profile changed')
        profiles.append((ref, value))
    image = Image(modules['client.dll']['path'], modules['client.dll']['sha256'])
    porter = Porter(image, image)
    functions, targets = [], collections.defaultdict(set)
    for ref, profile in profiles:
        if 'functions' not in profile:
            continue
        io.require(profile['client']['path'] == str(image.path), 'Explicit client function profile required')
        for function in profile['functions']:
            previous = decode_retained(function['instructions'], image.base)
            entry = function['entry']
            io.require(previous and previous[0].address == image.base+entry, 'Retained CFG entry required')
            raw, mask = prefix_signature(previous)
            record = dict(profile=ref, name=function['name'], previous_entry=hex(entry), signature_bytes=len(raw))
            if len(raw) < 24:
                candidates = [entry]
                record['candidate_method'] = 'old_entry_only_requires_separate_table_binding'
            else:
                candidates = porter.sig_hits(raw, mask, pdata_only=False)
                record['candidate_method'] = 'complete_contiguous_prefix_signature'
            record['candidates'] = [hex(at) for at in candidates]
            if len(candidates) != 1:
                record['state'] = 'absent_or_nonunique_entry'
                functions.append(record)
                continue
            actual, external = cfg(image, candidates[0])
            record.update(current_entry=hex(candidates[0]), previous_instruction_count=len(previous),
                          current_instruction_count=len(actual), external_jumps=external)
            same = len(previous) == len(actual) and all(normalized(a) == normalized(b) for a, b in zip(previous, actual))
            record['state'] = 'normalized_cfg_equal' if same else 'cfg_changed'
            if same:
                mapping = {a.address-image.base: b.address-image.base for a, b in zip(previous, actual)}
                paired = []
                for original, current in zip(previous, actual):
                    old, new = row(image, original), row(image, current)
                    if 'target_rva' in old:
                        old_target, new_target = int(old['target_rva'], 0), int(new['target_rva'], 0)
                        io.require(old_target not in mapping or mapping[old_target] == new_target, 'Internal CFG branch differs')
                        targets[old_target].add(new_target)
                    io.require(len(old.get('rip_rvas', [])) == len(new.get('rip_rvas', [])), 'RIP operand shape differs')
                    for a, b in zip(old.get('rip_rvas', []), new.get('rip_rvas', [])):
                        targets[int(a, 0)].add(int(b, 0))
                    paired.append(dict(previous=old, current=new))
                    targets[original.address-image.base].add(current.address-image.base)
                record['paired_instructions'] = paired
            else:
                record['current_instructions'] = [row(image, ins) for ins in actual]
            functions.append(record)
    mappings = [dict(previous_rva=hex(old), current_rvas=[hex(at) for at in sorted(values)],
                     status='consistent' if len(values) == 1 else 'conflict') for old, values in sorted(targets.items())]
    io.require(io.pin(tr['path']) == tr and io.pin(image.path) == modules['client.dll'] and
               all(io.pin(ref['path']) == ref for ref, _ in profiles), 'Static input changed')
    result = dict(schema='retained-pose-cfg-port.2000947.v1', producer=io.pin(__file__), triage=tr,
        client=modules['client.dll'], functions=functions, target_mappings=mappings,
        counts=dict(functions=len(functions), normalized_cfg_equal=sum(r['state'] == 'normalized_cfg_equal' for r in functions),
                    changed_or_unresolved=sum(r['state'] != 'normalized_cfg_equal' for r in functions),
                    target_mappings=len(mappings), conflicting_target_mappings=sum(r['status'] != 'consistent' for r in mappings)),
        native_execution=False, capture_admitted=False, conversion_qualified=False,
        limitations='Relative target mappings are observed correspondences, not target semantic proof. '
        'Short getters require independent vtable binding. Unrecorded paths, resources, data and live behavior remain unqualified.')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), counts=result['counts'])))


if __name__ == '__main__':
    main()
