"""Locate changed retained code fragments without an old DLL or guessed offset.

Unique masked fragment matches are candidates only. Direct-branch and RIP
targets stay in the report for the subsequent full-function/data port.
"""
import argparse
import json
from pathlib import Path

from .port_client_static import Image, Porter, mask_of, md, row
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v2 import document


def complete_mask(raw, address):
    instructions = list(md.disasm(raw, address))
    if not instructions or sum(ins.size for ins in instructions) != len(raw):
        return None
    return [masked for ins in instructions for masked in mask_of(ins)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--triage', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    triage_ref, triage = document(args.triage)
    io.require(triage['schema'] == 'pose-profile-static-triage.2000947.v1' and not triage['capture_admitted'], 'Static target triage required')
    images, unique, result = {}, {}, []
    for span in triage['spans']:
        if span['status'] != 'changed' or span['bytes'] < 24:
            continue
        key = (span['current_module']['path'], span['rva'], span['expected_hex'])
        unique.setdefault(key, []).append(dict(profile=span['profile'], location=span['location']))
    for (path, previous_rva, raw_hex), origins in unique.items():
        if path not in images:
            ref = next(ref for ref in triage['installed_modules'].values() if ref['path'] == path)
            images[path] = Image(path, ref['sha256'])
        image = images[path]
        raw = bytes.fromhex(raw_hex)
        mask = complete_mask(raw, image.base+int(previous_rva, 0))
        record = dict(previous_rva=previous_rva, bytes=len(raw), origins=origins, module=path)
        if mask is None or sum(not bit for bit in mask) < 16:
            record.update(state='not_a_complete_distinctive_code_fragment', candidates=[])
        else:
            hits = Porter(image, image).sig_hits(raw, mask, pdata_only=False)
            record.update(state='unique_fragment_candidate' if len(hits) == 1 else 'nonunique_fragment' if hits else 'absent_fragment',
                          candidates=[hex(hit) for hit in hits], displacement_bytes_masked=sum(mask))
            if len(hits) == 1:
                current = image.read(hits[0], len(raw))
                instructions = list(md.disasm(current, image.base+hits[0]))
                io.require(sum(ins.size for ins in instructions) == len(raw), 'Whole relocated instruction fragment required')
                record['current_instructions'] = [row(image, ins) for ins in instructions]
        result.append(record)
    io.require(all(io.pin(ref['path']) == ref for ref in triage['installed_modules'].values()) and
               io.pin(triage_ref['path']) == triage_ref, 'Static inputs changed')
    report = dict(schema='retained-pose-span-location.2000947.v1', producer=io.pin(__file__), triage=triage_ref,
        fragments=result, counts={key: sum(r['state'] == key for r in result) for key in
          ('unique_fragment_candidate', 'nonunique_fragment', 'absent_fragment', 'not_a_complete_distinctive_code_fragment')},
        native_execution=False, capture_admitted=False, conversion_qualified=False, promoted=False,
        limitations='Retained fragments are not complete function, vtable or data proofs. '
        'Masked target displacements require separate verification. A unique hit is not native admission.')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), counts=report['counts'])))


if __name__ == '__main__':
    main()
