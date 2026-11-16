"""Read-only class/sendtable/instancebaseline census for three Source 2 demos.

This compares fields by class/serializer name, never by class ID: the IDs move
between builds. It deliberately does not claim to decode packet entity writes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from augment_ag2_schema import sendtable, unpack
from inventory_animated_assets import baselines, class_names
from restore_probe import fields


SYMBOL_TAGS = {1, 2, 7, 9, 10, 12}
PRIORITY_WORDS = ('player', 'weapon', 'projectile', 'bomb', 'ragdoll')
PRIORITY_EXACT = {
    'CAK47', 'CC4', 'CDEagle', 'CFlashbang', 'CHEGrenade', 'CIncendiaryGrenade',
    'CKnife', 'CMolotovGrenade', 'CSmokeGrenade', 'CPlantedC4',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def description(raw, symbols):
    out = []
    for tag, wire, value, _ in fields(raw):
        if tag in SYMBOL_TAGS and wire == 0:
            value = symbols[value]
        elif isinstance(value, bytes):
            value = value.hex()
        out.append([tag, wire, value])
    return out


def descriptor(raw, symbols):
    parts = description(raw, symbols)
    name = next((v for tag, _, v in parts if tag == 2), None)
    return {'name': name, 'descriptor': parts}


def schema(flat):
    symbols, serializers, descriptors, named = unpack(flat)
    by_name = {}
    for key, (_, raw) in named.items():
        entries = [descriptor(descriptors[value], symbols)
                   for tag, _, value, _ in fields(raw) if tag == 3]
        by_name[f'{key[0]}@{key[1]}'] = entries
    return by_name


def schema_diff(left, right):
    result = {}
    for name in sorted(set(left) | set(right)):
        old = left.get(name)
        new = right.get(name)
        if old == new:
            continue
        if old is None or new is None:
            result[name] = {'status': 'added' if old is None else 'removed',
                            'old_field_count': len(old) if old else 0,
                            'new_field_count': len(new) if new else 0}
            continue
        old_fields = {row['name']: row['descriptor'] for row in old}
        new_fields = {row['name']: row['descriptor'] for row in new}
        result[name] = {
            'status': 'changed', 'old_field_count': len(old),
            'new_field_count': len(new),
            'old_only': sorted(set(old_fields) - set(new_fields)),
            'new_only': sorted(set(new_fields) - set(old_fields)),
            'descriptor_changed': sorted(k for k in old_fields.keys() & new_fields.keys()
                                         if old_fields[k] != new_fields[k]),
            'field_order_changed': ([row['name'] for row in old] !=
                                    [row['name'] for row in new]),
        }
    return result


def load(path):
    raw = path.read_bytes()
    names = class_names(raw)
    baseline_by_id = baselines(raw)
    flat, _ = sendtable(raw)
    baseline_by_name = {names[class_id]: data for class_id, data in baseline_by_id.items()
                        if class_id in names}
    return {
        'path': str(path.resolve()), 'bytes': len(raw), 'sha256': digest(raw),
        'sendtable_sha256': digest(flat),
        'class_count': len(names), 'baseline_count': len(baseline_by_id),
        'classes': {name: class_id for class_id, name in names.items()},
        'baselines': baseline_by_name, 'schema': schema(flat),
    }


def merge_controls(primary, extras):
    merged = dict(primary)
    merged['classes'] = dict(primary['classes'])
    merged['baselines'] = dict(primary['baselines'])
    merged['recordings'] = [{key: primary[key] for key in
                             ('path', 'bytes', 'sha256', 'baseline_count')}]
    merged['baseline_variants'] = {}
    for extra in extras:
        if extra['sendtable_sha256'] != primary['sendtable_sha256']:
            raise ValueError('Current controls have different flattened sendtables')
        if extra['classes'] != primary['classes']:
            raise ValueError('Current controls have different class IDs/names')
        for name, data in extra['baselines'].items():
            if name in merged['baselines'] and merged['baselines'][name] != data:
                merged['baseline_variants'].setdefault(name, [digest(merged['baselines'][name])])
                merged['baseline_variants'][name].append(digest(data))
            else:
                merged['baselines'].setdefault(name, data)
        merged['recordings'].append({key: extra[key] for key in
                                     ('path', 'bytes', 'sha256', 'baseline_count')})
    merged['baseline_count'] = len(merged['baselines'])
    return merged


def inspect_baseline(binary, demo_path, data, class_id):
    with tempfile.TemporaryDirectory(prefix='schema-census-') as temp_dir:
        temp_path = Path(temp_dir) / 'baseline.bin'
        temp_path.write_bytes(data)
        result = subprocess.run([str(binary), 'inspect', str(demo_path), str(temp_path),
                                 str(class_id)], capture_output=True, text=True)
    if result.returncode:
        return {'error': result.stderr.strip()[:500]}
    fields_decoded = json.loads(result.stdout)
    needles = ('team', 'pawn', 'alive', 'health', 'model', 'anim', 'weapon', 'item',
               'paint', 'seed', 'wear', 'sticker', 'owner', 'defus', 'bomb', 'ragdoll',
               'life', 'skeleton', 'graph', 'render', 'movement')
    selected = [{'name': row['name'], 'value': row['value'], 'path': row['path']}
                for row in fields_decoded
                if any(word in row['name'].lower() for word in needles)]
    return {'field_count': len(fields_decoded), 'key_fields': selected}


def priority(name):
    return any(word in name.lower() for word in PRIORITY_WORDS) or name in PRIORITY_EXACT


def baseline_summary(data):
    if data is None:
        return None
    return {'bytes': len(data), 'sha256': digest(data)}


def summarize(source, candidate, control, inspect_binary=None):
    sources = {'original': source, 'candidate': candidate, 'control': control}
    control_origin = {}
    if inspect_binary:
        for recording in control.get('recordings', []):
            for class_name in load(Path(recording['path']))['baselines']:
                control_origin.setdefault(class_name, recording['path'])
    names = sorted({name for item in sources.values() for name in item['classes'] if priority(name)})
    rows = []
    for name in names:
        row = {'class_name': name}
        for key, item in sources.items():
            row[key] = {'class_id': item['classes'].get(name),
                        'baseline': baseline_summary(item['baselines'].get(name)),
                        'serializer': next((k for k in item['schema']
                                            if k.startswith(name + '@')), None)}
        if inspect_binary and row['original']['baseline'] and row['control']['baseline']:
            for key, item in sources.items():
                if item['baselines'].get(name) is not None:
                    # An extra control may be the recording supplying this baseline.
                    demo_path = item['path']
                    if key == 'control':
                        demo_path = control_origin[name]
                    row[key]['decoded_baseline'] = inspect_baseline(
                        inspect_binary, demo_path, item['baselines'][name], item['classes'][name])
        rows.append(row)
    diffs = {
        'original_to_candidate': schema_diff(source['schema'], candidate['schema']),
        'original_to_control': schema_diff(source['schema'], control['schema']),
        'candidate_to_control': schema_diff(candidate['schema'], control['schema']),
    }
    return {
        'sources': {key: {k: v for k, v in item.items()
                          if k not in ('classes', 'baselines', 'schema')}
                    for key, item in sources.items()},
        'priority_classes': rows,
        'serializer_diffs': diffs,
        'method': 'ClassInfo names, flattened SendTables descriptor names/types/metadata, '
                  'and first ordinary instancebaseline entry; packet entity writes not decoded.',
    }


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('original', type=Path)
    ap.add_argument('candidate', type=Path)
    ap.add_argument('control', type=Path)
    ap.add_argument('output', type=Path)
    ap.add_argument('--extra-control', action='append', type=Path, default=[])
    ap.add_argument('--inspect-binary', type=Path)
    args = ap.parse_args()
    control = merge_controls(load(args.control), [load(path) for path in args.extra_control])
    report = summarize(load(args.original), load(args.candidate), control, args.inspect_binary)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'output': str(args.output), 'priority_classes': len(report['priority_classes']),
                      'serializer_diff_counts': {key: len(value) for key, value in report['serializer_diffs'].items()}}))
