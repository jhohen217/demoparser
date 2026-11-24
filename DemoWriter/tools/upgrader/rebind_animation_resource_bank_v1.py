"""Rebind an immutable animation bank when its installed resource bytes are identical."""

import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


def rebind(receipt, out):
    """Publish a separate manifest against the current VPK directory layout."""
    fresh_directory(out)
    prior, manifest = io.document(receipt['manifest']['path'])
    original = receipt['environment']
    assets = manifest['assets']
    io.require(prior == receipt['manifest'] and manifest['schema'] == 'current-animation-resource-bank.v1'
               and manifest['environment'] == original and assets and len(assets) == receipt['selected_resource_count'],
               'Complete immutable animation bank required')
    vpk = io.GAME/'csgo/pak01_dir.vpk'
    io.require(Path(original['vpk']['path']) == vpk, 'Animation bank must bind the installed game path')
    installed, raw = io.opened(vpk, keep=True)
    entries, start = vpk_entries(raw)
    exporter = original['exporter']
    libraries = original['libraries']
    library_dir = Path(libraries[0]['path']).parent

    def tools_unchanged():
        names = ('ValveResourceFormat.dll', 'ValveKeyValue.dll')
        return (io.pin(exporter['path']) == exporter
                and [io.opened(library_dir/name, roots=(library_dir,))[0] for name in names] == libraries)

    io.require(tools_unchanged(), 'Original animation exporter or libraries changed')

    rebound = {}
    for name, saved in assets.items():
        io.require(name in entries, f'Installed animation asset is missing: {name}')
        _, source = read_vpk_entry(vpk, start, entries[name])
        compiled, metadata = saved['compiled'], saved['metadata']
        io.require(source['sha256'] == saved['source']['sha256'] == compiled['sha256'],
                   f'Installed animation payload changed: {name}')
        io.require(io.pin(compiled['path']) == compiled and io.pin(metadata['path']) == metadata,
                   f'Cached compiled animation or metadata changed: {name}')
        rebound[name] = saved | {'source': source}

    io.require(io.pin(vpk) == installed and io.pin(prior['path']) == prior and tools_unchanged(),
               'An animation bank input changed during rebinding')
    out.mkdir()
    path = out/'bank.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(manifest | {'environment': original | {'vpk': installed}, 'assets': rebound}, stream, indent=2)
        stream.write('\n')
    return dict(schema='identical-animation-bank-rebind.v1', prior=prior, manifest=io.pin(path),
                original=original['vpk'], installed=installed, verified_payloads=len(rebound))
