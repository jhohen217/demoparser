"""Check the installed payloads when Steam replaces a timing trace's VPK directory."""

from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


def rebind_legacy_viewmodel(trace, source, bank, interval):
    """Admit a timing rebuild against an exact, previously covered source."""
    from . import legacy_glock_timing_v1 as legacy
    from .weapon_idle_driver_v2 import driver_profile

    prior = trace['weapon_idle_driver']
    current = driver_profile()
    prior_static, current_static = prior['static_proof'], current['static_proof']
    _, proof = io.document(current_static['path'])
    def parameters(driver):
        return {key: value for key, value in driver.items() if key not in ('client', 'static_proof')}

    io.require(trace['schema'] == 'legacy-built-timing-trace.v1' and trace['source'] == source
               and trace['full_coverage'] is True and 'glock_burst_subshots' in trace
               and interval == 1/64 and prior['client']['sha256'] == legacy.CLIENT
               and trace['item_catalog']['vpk']['sha256'] == legacy.VPK
               and proof['reference'] == prior_static and proof['reference_client']['sha256'] == legacy.CLIENT
               and io.pin(current_static['path']) == current_static and io.pin(prior_static['path']) == prior_static
               and parameters(prior) == parameters(current),
               'A checked legacy timing trace and matching installed idle driver are required')
    binding = bind_timing_assets(trace)
    io.require(binding['method'] == 'payload-sha256' and bank.vpk_ref == binding['installed'],
               'Legacy viewmodel policies require verified identical installed timing payloads')
    return binding | {'original_client': prior['client'], 'installed_driver': current_static,
                      'original_driver': prior_static}


def matches_calibration_assets(environment, bank, binding):
    if environment == bank.environment:
        return True
    return (binding is not None and environment['vpk'] == binding['original']
            and bank.vpk_ref == binding['installed']
            and environment | {'vpk': binding['installed']} == bank.environment)


def bind_timing_assets(trace):
    catalog = trace['item_catalog']
    cached = trace['resource_bank']
    previous = catalog['vpk']
    vpk = io.GAME / 'csgo/pak01_dir.vpk'
    io.require(cached['environment']['vpk'] == previous and Path(previous['path']) == vpk,
               'Timing trace must bind its original installed VPK')
    installed = io.pin(vpk)
    if installed == previous:
        return dict(method='same-directory', original=previous, installed=installed)

    manifest_ref, manifest = io.document(cached['manifest']['path'])
    models = catalog['compiled_models']
    assets = manifest['assets']
    io.require(manifest_ref == cached['manifest'] and manifest['schema'] == 'current-animation-resource-bank.v1'
               and manifest['environment'] == cached['environment'] and len(assets) == cached['selected_resource_count']
               and assets and models['vpk'] == previous and models['payloads'],
               'Complete immutable timing resource and model inventory required')
    item = catalog['item_schema']
    records = [(item['path'], item), *((row['path'], row) for row in models['payloads']),
               *((name, row['source']) for name, row in assets.items())]
    paths = {name for name, _ in records}
    io.require(len(paths) == len(records), 'Duplicate timing payload paths')
    entries, data_start = vpk_entries(vpk.read_bytes())
    for name, expected in records:
        io.require(name in entries, f'Timing payload missing from installed VPK: {name}')
        _, actual = read_vpk_entry(vpk, data_start, entries[name])
        io.require(actual['sha256'] == expected['sha256'], f'Installed timing payload changed: {name}')
    io.require(io.pin(vpk) == installed and io.pin(manifest_ref['path']) == manifest_ref,
               'Timing asset inputs changed during payload verification')
    return dict(method='payload-sha256', original=previous, installed=installed, resource_manifest=manifest_ref,
                verified_payloads=len(paths))


def check_binding_unchanged(binding):
    refs = [binding['installed']]
    if 'resource_manifest' in binding:
        refs.append(binding['resource_manifest'])
    if 'installed_driver' in binding:
        refs.extend((binding['installed_driver'], binding['original_driver']))
    io.require(all(io.pin(ref['path']) == ref for ref in refs), 'A verified timing asset input changed')
