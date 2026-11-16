"""Inventory model handles in baselines and entity packets against shipped VPK paths.

This is a read-only coverage report for the 14055-to-current restoration work.
It does not assume that every class with a model handle actually spawns.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

import cramjam

from restore_probe import fields, frames
from source2_resource_id import resource_id


MODEL_VALUE = re.compile(r'U64\((\d+)\)')
VPK_MODEL = re.compile(r'^(\S+\.vmdl_c) CRC:\S+ size:(\d+)\s*$')


def one(row, key):
    values = [value for tag, _, value, _ in fields(row) if tag == key]
    if len(values) != 1:
        raise ValueError(f'Expected one tag {key}, got {len(values)}')
    return values[0]


def class_names(demo):
    frame = next((payload for _, command, _, payload, _ in frames(demo)
                  if command & ~64 == 5), None)
    if frame is None:
        raise ValueError('No DEM_ClassInfo')
    decoded = bytes(cramjam.snappy.decompress_raw(frame))
    return {int(one(row, 1)): one(row, 2).decode()
            for tag, _, row, _ in fields(decoded) if tag == 1}


def baselines(demo):
    found = {}
    for _, command, _, payload, _ in frames(demo):
        if command & ~64 != 6:
            continue
        decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
        for tag, _, table, _ in fields(decoded):
            if tag != 1 or one(table, 1) != b'instancebaseline':
                continue
            for entry_tag, _, entry, _ in fields(table):
                if entry_tag != 2:
                    continue
                key = one(entry, 1)
                if not key.isdigit():
                    continue  # Alternate baseline (for example "37:0").
                class_id = int(key)
                data = one(entry, 2)
                if class_id in found and found[class_id] != data:
                    raise ValueError(f'Baseline for class {class_id} changes across frames')
                found[class_id] = data
    return found


def vpk_models(vpk, cli):
    result = subprocess.run([str(cli), '-i', str(vpk), '--vpk_list'],
                            check=True, capture_output=True, text=True,
                            encoding='utf-8', errors='replace')
    by_id = {}
    for line in result.stdout.splitlines():
        match = VPK_MODEL.match(line)
        if not match:
            continue
        path = match[1][:-2]
        by_id[resource_id(path)] = {'path': path, 'bytes': int(match[2])}
    return by_id


def build(demo_path, vpk_path, cli, inspect_binary, restore_models=None):
    demo = demo_path.read_bytes()
    classes = class_names(demo)
    entries = baselines(demo)
    model_paths = vpk_models(vpk_path, cli)
    rows = []
    with tempfile.TemporaryDirectory(prefix='demo-asset-inventory-') as temp:
        baseline_path = Path(temp) / 'baseline.bin'
        for class_id, baseline in sorted(entries.items()):
            baseline_path.write_bytes(baseline)
            result = subprocess.run([str(inspect_binary), 'inspect',
                                     str(demo_path), str(baseline_path), str(class_id)],
                                    capture_output=True, text=True)
            if result.returncode:
                rows.append({'class_id': class_id, 'class_name': classes.get(class_id),
                             'inspect_error': result.stderr.strip()})
                continue
            details = json.loads(result.stdout)
            models = []
            for item in details:
                if not item['name'].endswith('.m_hModel'):
                    continue
                match = MODEL_VALUE.fullmatch(item['value'])
                if not match:
                    continue
                model_id = int(match[1])
                if model_id == 0:
                    continue
                models.append({'id': f'0x{model_id:016X}', 'field_path': item['path'],
                               'shipped': model_paths.get(model_id)})
            if models:
                rows.append({'class_id': class_id, 'class_name': classes.get(class_id),
                             'models': models})
    packet_models = []
    if restore_models is not None:
        result = subprocess.run([str(restore_models), 'scan', str(demo_path)],
                                check=True, capture_output=True, text=True)
        for entry in json.loads(result.stdout):
            model_id = int(entry['id'], 0)
            packet_models.append({'id': entry['id'], 'writes': entry['writes'],
                                  'shipped': model_paths.get(model_id)})
    return {'source': str(demo_path), 'vpk': str(vpk_path),
            'class_count': len(classes), 'baseline_class_count': len(entries),
            'model_count': len(model_paths), 'rows': rows,
            'packet_models': packet_models}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('demo', type=Path)
    parser.add_argument('vpk', type=Path)
    parser.add_argument('cli', type=Path)
    parser.add_argument('inspect_binary', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--restore-models', type=Path,
                        help='Scan packet model writes with the Rust entity decoder')
    args = parser.parse_args()
    report = build(args.demo, args.vpk, args.cli, args.inspect_binary,
                   args.restore_models)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({'output': str(args.output), 'class_count': report['class_count'],
                      'baseline_class_count': report['baseline_class_count'],
                      'model_rows': len(report['rows']),
                      'packet_models': len(report['packet_models'])}))
