"""Rebuild core history proofs with verified current code/target mappings.

Creates explicit source successors and runs their static proof builders. It
does not relabel old JSON profiles. Historical source and profiles stay intact.
"""
import argparse
import importlib
import json
from pathlib import Path
import re

from .port_client_static import Image, cfg, row
from .port_retained_pose_functions_2000947_v1 import decode_retained, normalized
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v2 import document


NAMES = (
    'procedural_eye_v1', 'qangle_history_v1', 'qangle_history_v2', 'qangle_history_v3', 'qangle_history_v4',
    'body_pose_history_v1', 'body_pose_history_v2', 'scene_transform_history_v1',
    'scene_transform_history_v2', 'scene_transform_history_v3', 'demo_prediction_v1',
)


def file_stem(name, build):
    kind, version = name.rsplit('_', 1)
    return kind+'_'+build+'_'+version


def replace_rvas(text, mappings):
    return re.sub(r'0x[0-9a-fA-F]+', lambda hit: hex(mappings.get(int(hit[0], 16), int(hit[0], 16))), text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase port receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    root = Path(__file__).parents[1]
    cr, control = document(io.SCRATCH/'retained-pose-cfg-port-2000947-v2.json')
    lr, locations = document(io.SCRATCH/'retained-pose-span-location-2000947-v1.json')
    io.require(control['counts']['normalized_cfg_equal'] == control['counts']['functions'] == 32 and
               not control['counts']['conflicting_target_mappings'], 'Complete retained CFG port required')
    image = Image(control['client']['path'], control['client']['sha256'])
    mappings = {int(r['previous_rva'], 0): int(r['current_rvas'][0], 0) for r in control['target_mappings']}
    def add(a, b):
        io.require(a not in mappings or mappings[a] == b, 'Independent instruction/target mappings disagree')
        mappings[a] = b
    for fragment in locations['fragments']:
        io.require(fragment['state'] == 'unique_fragment_candidate', 'Unique retained fragment required')
        original_ref = fragment['origins'][0]['profile']
        io.require(io.pin(original_ref['path']) == original_ref, 'Retained fragment profile changed')
        _, profile = io.document(original_ref['path'])
        candidates = [v for key in ('witnesses', 'spans') for v in profile.get(key, [])
                      if v.get('rva') == fragment['previous_rva'] and v.get('instructions')]
        io.require(len(candidates) == 1, 'Exact complete stored fragment required')
        old = decode_retained(candidates[0]['instructions'], image.base)
        new = decode_retained(fragment['current_instructions'], image.base)
        io.require(len(old) == len(new) and all(normalized(a) == normalized(b) for a,b in zip(old,new)), 'Fragment opcode/member shape changed')
        for a, b in zip(old, new):
            add(a.address-image.base, b.address-image.base)
            add(a.address-image.base+a.size, b.address-image.base+b.size)
            ra, rb = row(image, a), row(image, b)
            for x,y in zip(ra.get('rip_rvas', []), rb.get('rip_rvas', [])):
                add(int(x, 0), int(y, 0))
    # This complete numerical routine was not declared by the old collector,
    # but is needed by the scene-profile dependency. Prove it before rebuilding.
    extra_ref, extra = io.document(root/'profiles/scene_transform_history_2000946_v2.json')
    old = decode_retained(extra['functions'][0]['instructions'], image.base)
    new, external = cfg(image, mappings[extra['functions'][0]['entry']])
    io.require(not external and len(old) == len(new) and all(normalized(a) == normalized(b) for a,b in zip(old,new)),
               'Complete scene quaternion polynomial changed')
    for a,b in zip(old,new):
        add(a.address-image.base, b.address-image.base)
        add(a.address-image.base+a.size, b.address-image.base+b.size)
    hashes = {'39DE4A6D1881EBF9726A43FFCB1E05CE12D007750053AFC52EED5A97B7D21C7D': image.sha256}
    outputs = []
    for name in NAMES:
        old_stem, new_stem = file_stem(name, '2000946'), file_stem(name, '2000947')
        old_source, new_source = Path(__file__).parent/('prove_'+old_stem+'.py'), Path(__file__).parent/('prove_'+new_stem+'.py')
        old_profile, new_profile = root/'profiles'/(old_stem+'.json'), root/'profiles'/(new_stem+'.json')
        text = old_source.read_text(encoding='utf8').replace('2000946', '2000947')
        text = replace_rvas(text, mappings)
        for before, after in hashes.items():
            text = text.replace(before, after)
        if new_source.exists():
            io.require(new_source.read_bytes() == text.encode('utf8'), 'Existing source successor differs')
        else:
            with new_source.open('x', encoding='utf8', newline='') as stream:
                stream.write(text)
        module = importlib.import_module('.prove_'+new_stem, __package__)
        value = module.build()
        io.require(value['client'] == control['client'], 'Rebuilt core profile must bind exact installed client')
        encoded = (json.dumps(value, indent=2)+'\n').encode('utf8')
        if new_profile.exists():
            io.require(new_profile.read_bytes() == encoded, 'Existing rebuilt profile differs')
        else:
            with new_profile.open('xb') as stream:
                stream.write(encoded)
        previous, current = io.pin(old_profile), io.pin(new_profile)
        hashes[previous['sha256']] = current['sha256']
        outputs.append(dict(previous_source=io.pin(old_source), source=io.pin(new_source), previous_profile=previous, profile=current))
        print(json.dumps(dict(name=new_stem, profile=current)), flush=True)
    io.require(io.pin(image.path) == control['client'], 'Installed client changed during proof rebuild')
    result = dict(schema='core-history-profile-rebuild.2000947.v1', producer=io.pin(__file__), cfg_port=cr,
        fragment_locations=lr, additional_complete_cfg=extra_ref, additional_cfg_instructions=len(new),
        source_and_profile_outputs=outputs, mappings=[dict(previous=hex(a),current=hex(b)) for a,b in sorted(mappings.items())],
        native_execution=False, capture_admitted=False, conversion_qualified=False,
        limitations='Rebuilt static proof builders only. Loaded code, complete new reader chain, numerical replay '
                     'and all original seam/conversion gates still require qualification.')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), profiles=len(outputs))))


if __name__ == '__main__':
    main()
