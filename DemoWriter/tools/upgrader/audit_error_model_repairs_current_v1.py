"""Recheck known ERROR-model causes against current installed assets.

This is a whole-demo typed resource/asset audit, not a renderer visibility,
lighting, native playback, or complete demo-conversion qualification.
"""
import argparse
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .weapon_model_resources_v1 import discover_counterparts, verify_payloads, manifest_paths_before_playback
from .nuke_brush_reference_v1 import map_payloads, WINDOW
from tools.source2_resource_id import resource_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--prior-weapon-repair', type=Path, required=True)
    parser.add_argument('--window-reference', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    demo = pin_demo(args.demo)
    prior_ref, prior = io.document(args.prior_weapon_repair)
    reference_ref, reference = io.document(args.window_reference)
    io.require(prior['schema'] == 'inherited-weapon-model-repair.v1'
               and prior['status'] == 'MODELS_CHECKED'
               and reference['schema'] == 'nuke-window-geometry-reference.v1',
               'Verified historical repair provenance required')
    data = read_demo(args.demo)
    candidates, mapping, _ = discover_counterparts(data)
    old_weapons = set(candidates) | set(prior['used_mapping'])
    targets = set(mapping.values()) | set(prior['used_mapping'].values())
    payloads = verify_payloads(targets)
    current_map, windows = map_payloads([m['path'] for m in reference['models']])
    io.require(current_map == reference['map'],
               'Map archive changed: geometry reference must be rederived before an availability claim')
    expected = {m['path']: m for m in reference['models']}
    io.require(all(all(w[k] == expected[w['path']][k] for k in
                       ('path', 'resource_id', 'bytes', 'crc32', 'sha256')) for w in windows),
               'Exact current window payloads required')
    registered = manifest_paths_before_playback(data)
    current_paths = {w['path'] for w in windows}
    old_windows = {p+'_c' for p in registered if WINDOW.fullmatch(p+'_c')
                   and p+'_c' not in current_paths}
    old_paths = sorted(old_weapons | old_windows)
    io.require(old_paths, 'Known unavailable-model candidates required')
    tools = Toolset()
    args.out.mkdir()
    ids = args.out/'known-unavailable-model-ids.json'
    with ids.open('x', encoding='utf8', newline='') as stream:
        json.dump(dict(candidate_path_resource_ids={p: f'0x{resource_id(p.removesuffix("_c")):016X}'
                                                   for p in old_paths}), stream, indent=2)
        stream.write('\n')
    audit_path = args.out/'typed-model-use.json'
    command = [str(tools.tool('audit-typed-resource-handles')), str(args.demo), str(ids), str(audit_path)]
    process = subprocess.run(command, capture_output=True, text=True, timeout=600)
    io.require(process.returncode == 0, 'Whole-demo typed model audit failed: '+process.stderr[-2000:])
    audit_ref, audit = io.document(audit_path)
    io.require(audit['source_demo_sha256'] == demo['sha256']
               and audit['exporter_sha256'] == tools.receipt()['tools']['audit-typed-resource-handles']['sha256'],
               'Whole-demo typed model audit inputs differ')
    io.require(not audit['matches'], 'Known unavailable model handles remain in effective creates/packet writes')
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == demo and io.pin(args.prior_weapon_repair) == prior_ref
               and io.pin(args.window_reference) == reference_ref, 'Model audit inputs changed')
    report = dict(schema='current-known-error-model-repair-audit.v1', producer=io.pin(__file__),
                  demo=demo, prior_weapon_repair=prior_ref, window_reference=reference_ref,
                  current_weapon_payloads=payloads, current_map=current_map, current_window_payloads=windows,
                  old_weapon_paths=sorted(old_weapons), old_window_paths=sorted(old_windows),
                  typed_model_audit=audit_ref, unavailable_typed_model_matches=0, toolset=tools.receipt(),
                  command=command, exit_code=process.returncode, stdout=process.stdout[-4000:],
                  stderr=process.stderr[-4000:], known_error_model_resource_checks_passed=True,
                  all_possible_missing_resources_checked=False, native_renderer_qualified=False,
                  black_props_or_lighting_qualified=False, conversion_qualified=False, promoted=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), known_unavailable_model_matches=0,
                          checked_weapon_targets=len(targets), checked_current_windows=len(windows),
                          native_renderer_qualified=False)))


if __name__ == '__main__':
    main()
