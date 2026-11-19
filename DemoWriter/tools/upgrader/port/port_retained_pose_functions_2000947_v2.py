"""Resolve retained pose CFGs using concrete RTTI slots and verified callers.

Identical template functions are not selected by proximity or an old address.
Table bindings come from the exact previously proved profile/type/slot tuples.
"""
import argparse
import collections
import json
from pathlib import Path

from .port_client_static import Image, Porter, cfg, row
from .port_retained_pose_functions_2000947_v1 import decode_retained, normalized, prefix_signature
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v2 import document


def anchors(image, profiles):
    body = '.?AV?$CInterpolatedVarProcedural@UInterpolatedAnimGraph2State_t@@@@'
    scene = '.?AV?$CInterpolatedVarProceduralUsingOwnerLerp@UTransformHistory_t@@VCGameSceneNode@@@@'
    tuples = [
        ('body_pose_history_2000946_v1.json', 'vtable', body, 0x90, 'history_value_size'),
        ('body_pose_history_2000946_v2.json', 'history_vtable', body, 0x38, 'history_interpolate'),
        ('body_pose_history_2000946_v2.json', 'history_vtable', body, 0x70, 'last_phase_selector_store'),
        ('body_pose_history_2000946_v2.json', 'pawn_vtable', '.?AVC_CSPlayerPawn@@', 0x3c8, 'pawn_interpolate'),
        ('scene_transform_history_2000946_v1.json', 'vtable', scene, 0x38, 'interpolation_dispatch'),
        ('scene_transform_history_2000946_v1.json', 'vtable', scene, 0x90, 'history_value_size'),
        ('scene_transform_history_2000946_v3.json', 'vtable', scene, 0x70, 'actual_selector_store'),
        ('scene_transform_history_2000946_v3.json', 'vtable', scene, 0x20, 'apply_newest_history_snapshot'),
    ]
    by_name = {Path(ref['path']).name: (ref, value) for ref, value in profiles}
    result = []
    for name, key, typename, slot, function in tuples:
        ref, value = by_name[name]
        old, = [r['entry'] for r in value['functions'] if r['name'] == function]
        new_table, = Porter(image, image).rtti_find(image, 'vtable', typename, 0, 0)
        target = image.u64(new_table+slot)-image.base
        result.append(dict(profile=ref, type_name=typename, previous_table=hex(value[key]),
                           current_table=hex(new_table), slot=hex(slot), previous_entry=hex(old),
                           current_entry=hex(target), table_slot_hex=image.read(new_table+slot, 8).hex()))
    return result


def constrain(candidates, targets):
    """Require a unique supported destination; never guess among template hits."""
    if targets:
        io.require(len(targets) == 1, 'Disagreeing independent address anchors')
        return sorted(set(candidates) & targets)
    return candidates


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--triage', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    tr, triage = document(args.triage)
    io.require(triage['schema'] == 'pose-profile-static-triage.2000947.v1', 'Exact target triage required')
    profiles = []
    for ref in triage['retained_profiles']:
        actual, value = io.document(ref['path'])
        io.require(actual == ref, 'Retained profile changed')
        profiles.append((ref, value))
    client = triage['installed_modules']['client.dll']
    image = Image(client['path'], client['sha256'])
    porter, targets = Porter(image, image), collections.defaultdict(set)
    table_bindings = anchors(image, profiles)
    for binding in table_bindings:
        targets[int(binding['previous_table'], 0)].add(int(binding['current_table'], 0))
        targets[int(binding['previous_entry'], 0)].add(int(binding['current_entry'], 0))
    pending, results = [], []
    for ref, profile in profiles:
        for function in profile.get('functions', []):
            previous = decode_retained(function['instructions'], image.base)
            io.require(previous[0].address == image.base+function['entry'], 'Retained entry differs')
            raw, mask = prefix_signature(previous)
            candidates = porter.sig_hits(raw, mask, pdata_only=False)
            io.require(len(candidates) <= 64, 'Bounded candidates required')
            pending.append((ref, function, previous, candidates))
    while pending:
        remaining, advanced = [], False
        for ref, function, previous, all_candidates in pending:
            supported = constrain(all_candidates, targets.get(function['entry'], set()))
            if len(supported) != 1:
                remaining.append((ref, function, previous, all_candidates))
                continue
            current_entry = supported[0]
            actual, external = cfg(image, current_entry)
            record = dict(profile=ref, name=function['name'], previous_entry=hex(function['entry']),
                current_entry=hex(current_entry), signature_candidates=[hex(at) for at in all_candidates],
                resolution='concrete_table_or_verified_caller' if len(all_candidates) != 1 else 'unique_signature',
                previous_instruction_count=len(previous), current_instruction_count=len(actual), external_jumps=external)
            same = len(previous) == len(actual) and all(normalized(a) == normalized(b) for a, b in zip(previous, actual))
            record['state'] = 'normalized_cfg_equal' if same else 'cfg_changed'
            if same:
                mapping = {a.address-image.base: b.address-image.base for a, b in zip(previous, actual)}
                record['paired_instructions'] = []
                for a, b in zip(previous, actual):
                    old, new = row(image, a), row(image, b)
                    if 'target_rva' in old:
                        original, current = int(old['target_rva'], 0), int(new['target_rva'], 0)
                        io.require(original not in mapping or mapping[original] == current, 'Internal CFG differs')
                        targets[original].add(current)
                    io.require(len(old.get('rip_rvas', [])) == len(new.get('rip_rvas', [])), 'RIP shape differs')
                    for x, y in zip(old.get('rip_rvas', []), new.get('rip_rvas', [])):
                        targets[int(x, 0)].add(int(y, 0))
                    targets[a.address-image.base].add(b.address-image.base)
                    record['paired_instructions'].append(dict(previous=old, current=new))
            else:
                record['current_instructions'] = [row(image, ins) for ins in actual]
            results.append(record)
            advanced = True
        if not advanced:
            for ref, function, previous, candidates in remaining:
                results.append(dict(profile=ref, name=function['name'], previous_entry=hex(function['entry']),
                    candidates=[hex(at) for at in candidates], state='unresolved_identity'))
            break
        pending = remaining
    mappings = [dict(previous_rva=hex(old), current_rvas=[hex(at) for at in sorted(values)],
                    status='consistent' if len(values) == 1 else 'conflict') for old, values in sorted(targets.items())]
    io.require(io.pin(tr['path']) == tr and io.pin(image.path) == client and
               all(io.pin(ref['path']) == ref for ref, _ in profiles), 'Static inputs changed')
    result = dict(schema='retained-pose-cfg-port.2000947.v2', producer=io.pin(__file__),
        primitive_producer=io.pin(Path(__file__).with_name('port_retained_pose_functions_2000947_v1.py')),
        triage=tr, client=client, table_bindings=table_bindings, functions=results, target_mappings=mappings,
        counts=dict(functions=len(results), normalized_cfg_equal=sum(r['state'] == 'normalized_cfg_equal' for r in results),
                    changed_or_unresolved=sum(r['state'] != 'normalized_cfg_equal' for r in results),
                    target_mappings=len(mappings), conflicting_target_mappings=sum(r['status'] != 'consistent' for r in mappings)),
        native_execution=False, capture_admitted=False, conversion_qualified=False,
        limitations='Complete retained CFG equality and concrete dispatch identity only. '
        'External target semantics, other profiles/data, resources and native controls remain required.')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), counts=result['counts'])))


if __name__ == '__main__':
    main()
