"""Extract named weapon rigs selected by the installed item schema; CPU only.

This is an additive asset manifest. It does not claim native attachment parity.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def pin(path):
    return {'path': str(Path(path).resolve()), 'sha256': sha(path)}


def kv(text):
    tokens = [m[0] for m in re.finditer(r'//[^\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+', text)
              if not m[0].startswith('//')]
    pos = 0

    def unquote(t):
        return t[1:-1] if t.startswith('"') else t

    def parse(nested=False):
        nonlocal pos
        result = []
        while pos < len(tokens):
            if tokens[pos] == '}':
                if not nested:
                    raise ValueError('Unexpected closing brace')
                pos += 1
                return result
            if pos + 1 >= len(tokens):
                raise ValueError('Missing KV value')
            key, value = tokens[pos:pos + 2]
            pos += 2
            result.append((unquote(key), parse(True) if value == '{' else unquote(value)))
        if nested:
            raise ValueError('Unclosed KV block')
        return result

    return parse()


def one(rows, key):
    values = [value for name, value in rows if name == str(key)]
    if len(values) != 1:
        raise ValueError(f'Expected one {key}, got {len(values)}')
    return values[0]


def selected_item(game, item):
    def selection_values(rows):
        for key in ('model_player', 'model_world', 'name', 'prefab'):
            if sum(name == key for name, _ in rows) > 1:
                raise ValueError(f'Ambiguous duplicate selection key: {key}')
        return dict(rows)

    definitions = [row for section, entries in game if section == 'items'
                   for key, row in entries if key == str(item)]
    definition = one([('definition', d) for d in definitions], 'definition')
    values = selection_values(definition)
    visiting = set()

    def prefab(name):
        if name in visiting:
            raise ValueError('Cyclic prefab ancestry')
        visiting.add(name)
        rows = [row for section, entries in game if section == 'prefabs'
                for key, row in entries if key == name]
        row = one([('prefab', p) for p in rows], 'prefab')
        result = {}
        selected = selection_values(row)
        for ancestor in selected.get('prefab', '').split():
            result.update(prefab(ancestor))
        result.update(selected)
        visiting.remove(name)
        return result

    inherited = {}
    for name in values.get('prefab', '').split():
        inherited.update(prefab(name))
    inherited.update(values)
    model = inherited['model_player']
    if model != inherited['model_world'] or not model.endswith('.vmdl'):
        raise ValueError('Ambiguous player/world model selection')
    return inherited, model


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--items', required=True, help='Comma-separated current item definitions')
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--manifest-output', type=Path, required=True)
    ap.add_argument('--base-manifest', type=Path, default=HERE / 'attachment-model-orders-14188-v4.json')
    a = ap.parse_args()
    items = [int(v) for v in a.items.split(',')]
    if not items or len(items) > 64 or len(items) != len(set(items)):
        raise ValueError('Require 1..64 distinct item definitions')
    catalog_path = HERE / 'current14188-presentation-assets-v2.json'
    catalog = json.loads(catalog_path.read_text())
    for key in ('vpk', 'vrf_cli', 'items_game'):
        row = catalog[key]
        if sha(row['path']) != row['sha256']:
            raise ValueError(f'Installed {key} changed')
    manifest = json.loads(a.base_manifest.read_text())
    game = one(kv(Path(catalog['items_game']['path']).read_text()), 'items_game')
    if a.output.exists() or a.manifest_output.exists():
        raise ValueError('Create-new output paths required')
    a.output.mkdir(parents=True)
    commands, models = [], []
    for item in items:
        definition, model = selected_item(game, item)
        for block in ('DATA', 'RERL'):
            argv = [catalog['vrf_cli']['path'], '-i', catalog['vpk']['path'], '-f', model + '_c', '-b', block]
            r = subprocess.run(argv, capture_output=True, timeout=120)
            out = a.output / f'item{item}-{block}.txt'
            err = a.output / f'item{item}-{block}.stderr.txt'
            out.write_bytes(r.stdout)
            err.write_bytes(r.stderr)
            commands.append({'argv': argv, 'returncode': r.returncode, 'stdout': pin(out), 'stderr': pin(err)})
            if r.returncode:
                raise ValueError(f'VRF failed for item {item}/{block}')
        dump = a.output / f'item{item}-DATA.txt'
        text = dump.read_text(encoding='utf-8-sig')
        if re.findall(r'^\s*m_name\s*=\s*"([^"]+)"', text, re.M)[0] != model:
            raise ValueError('Compiled model name differs from current item selection')

        def array(key):
            return one([(key, x) for x in re.findall(r'\b' + key + r'\s*=\s*\[([^\]]*)\]', text, re.S)], key)

        names = re.findall(r'"([^"\n]+)"', array('m_boneName'))
        parents = list(map(int, re.findall(r'-?\d+', array('m_nParent'))))
        if len(names) != len(parents) or len(names) != len(set(names)) or names.count('weapon') != 1:
            raise ValueError('Weapon rig order not qualified')
        for bone in range(len(names)):
            visited = set()
            current = bone
            while current != -1:
                if current < 0 or current >= len(names) or current in visited:
                    raise ValueError('Invalid or cyclic weapon bone ancestry')
                visited.add(current)
                current = parents[current]
        metadata_blocks = re.findall(r'\bweapon_metadata\s*=\s*\{([^{}]*)\}', text, re.S)
        if len(metadata_blocks) > 1:
            raise ValueError('Ambiguous compiled weapon metadata')
        holster = {}
        for key in ('holster_attachment_preferred', 'holster_attachment_fallback'):
            matches = re.findall(r'\b' + key + r'\s*=\s*"([^"\n]*)"', metadata_blocks[0]) if metadata_blocks else []
            if len(matches) > 1:
                raise ValueError('Ambiguous compiled holster metadata')
            if matches:
                holster[key] = matches[0]
        digest = hashlib.sha256(''.join(f'{i}\t{n}\t{parents[i]}\n' for i, n in enumerate(names)).encode()).hexdigest()
        row = {'resource': model + '_c', 'model': model, 'names': names, 'parents': parents,
               'bone_order_sha256': digest, 'mesh_groups': re.findall(r'"([^"\n]+)"', array('m_meshGroups')),
               'attachments': {}, 'weapon_metadata': {'current_item': item, 'designer': definition['name'],
               'item_class': definition.get('item_class'), 'prefab': definition.get('prefab'),
               'model_source': 'current items_game item and recursive prefab selection', **holster},
               'compiled_DATA': pin(dump)}
        models.append(row)
        existing = [m for m in manifest['models'] if m['model'] == model]
        if existing:
            raise ValueError('Model already represented in base manifest; do not duplicate')
        manifest['models'].append(row)
    proof = {'schema': 'current14188-item-weapon-rigs-proof.v2',
             'inputs': [pin(Path(__file__)), pin(catalog_path), pin(a.base_manifest)] +
                       [catalog[k] for k in ('vpk', 'vrf_cli', 'items_game')],
             'commands': commands, 'models': models, 'no_native': True, 'images': 0,
             'limits': ['Compiled holster names are published when present; body attachment joins, runtime transforms and GPU drawing are unmeasured.']}
    proof_path = a.output / 'proof.json'
    proof_path.write_text(json.dumps(proof, indent=2) + '\n')
    for row in proof['inputs'] + [pin(proof_path)] + [c[k] for c in commands for k in ('stdout', 'stderr')]:
        manifest['pins'][row['path']] = row['sha256']
    with a.manifest_output.open('x') as f:
        json.dump(manifest, f, indent=2)
        f.write('\n')
    print(json.dumps({'proof': pin(proof_path), 'manifest': pin(a.manifest_output),
                      'models': [(m['model'], len(m['names'])) for m in models]}, indent=2))


if __name__ == '__main__':
    main()
