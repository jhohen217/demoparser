"""Apply verified current model registrations to the independent Nuke match."""

import argparse
import json
from pathlib import Path
import subprocess

from replace_resource_manifest_paths import digest, manifest_inventory, repair
from source2_resource_id import resource_id

from .audit_nuke_precache_dependencies_v1 import WARNING, io
from .current_capture_2000939.validate_native_playback_2000947_v1 import passed
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .nuke_brush_reference_v1 import WINDOW
from .repair_weapon_precache_paths_current_v1 import registration_plan
from .weapon_model_resources_v1 import discover_counterparts, verify_payloads


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ('preflight', 'typed-model-availability', 'window-comparison',
                   'window-typed-proof', 'traversal', 'out'):
        parser.add_argument('--'+option, type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    fixture_ref, fixture = io.document(args.preflight)
    model_ref, model = io.document(args.typed_model_availability)
    geometry_ref, geometry = io.document(args.window_comparison)
    native_ref, native = io.document(args.traversal)
    parent = fixture['historical_candidate']
    io.require((fixture['source_protocol'], fixture['source_header'], fixture['map']) == (14055, 10231, 'de_nuke')
               and native['source_sha256'] == parent['sha256']
               and passed(native, fixture['next_native_seek_labels'])
               and model['demo'] == parent and model['known_error_model_resource_checks_passed']
               and model['unavailable_typed_model_matches'] == 0,
               'Full independent traversal and current typed model audit required')
    io.require(geometry['schema'] == 'nuke-window-resource-content-comparison.v1'
               and geometry['all_decoded_geometry_attributes_indices_transforms_equal']
               and geometry['all_shared_model_mesh_reference_data_equal'], 'Exact window asset comparison required')
    io.require(model['current_map'] in geometry['archives'], 'Window comparison used a different map')
    log_ref, buf = io.opened(args.traversal.with_name('netcon.private.log'), 2*1024**2, keep=True)
    warnings = set(WARNING.findall(buf.decode('utf8')))
    data = read_demo(parent['path'])
    manifests = manifest_inventory(data)
    old_weapons, equivalents, _ = discover_counterparts(data)
    io.require(set(old_weapons) == set(equivalents) == {p for p in warnings if p.startswith('phase2/weapons/')}
               and set(equivalents) <= set(model['old_weapon_paths'])
               and verify_payloads(equivalents.values()) == model['current_weapon_payloads'],
               'Every obsolete weapon registration requires its verified current asset')
    weapons, weapon_sha, selected = registration_plan(manifests, equivalents)
    weapon_frames = sorted({row['frame_index'] for row in selected})
    window_names = {p for p in warnings if WINDOW.fullmatch(p)}
    old_window, = window_names
    new_window = geometry['mapping'][old_window]
    window_ref, window_state = io.document(args.window_typed_proof)
    window_audit, window_result = io.document(window_state['after']['path'])
    ids_ref, ids = io.document(args.window_typed_proof.with_name('legacy-window-ids.json'))
    io.require(window_state['output'] == parent and window_state['installed_map'] == model['current_map']
               and window_state['after'] == window_audit and window_result['source_demo_sha256'] == parent['sha256']
               and window_result['candidate_ids_sha256'] == ids_ref['sha256'] and not window_result['matches']
               and int(ids['candidate_path_resource_ids'][old_window], 0) == resource_id(old_window.removesuffix('_c'))
               and new_window in {r['path'] for r in model['current_window_payloads']},
               'Verified installed counterpart and unused old window handle required')
    windows = {old_window.removesuffix('_c'): new_window.removesuffix('_c')}
    window_manifest, = (row for row in manifests if old_window.removesuffix('_c') in row['paths'])
    io.require((window_manifest['command'], window_manifest['network_type']) == (15, 8),
               'Only the Nuke spawn-group window registration may change')
    first, we = repair(data, weapons, parent['sha256'], weapon_sha)
    expected = weapons | windows
    del data
    result, wi = repair(first, windows, we['output_sha256'], window_manifest['manifest_sha256'])
    del first
    frames = sorted({*we['changed_frames'], *wi['changed_frames']})
    io.require(we['changed_frames'] == weapon_frames and wi['changed_frames'] == [window_manifest['frame_index']],
               'Unexpected physical manifest frame changes')
    for before, after in zip(manifests, manifest_inventory(result), strict=True):
        io.require(after['paths'] == [expected.get(p,p) for p in before['paths']]
                   and all(before[k] == after[k] for k in ('frame_index', 'command', 'tick', 'network_type', 'message_index')),
                   'Unrelated manifest record changed')
    args.out.mkdir()
    path = args.out/'candidate.dem'
    with path.open('xb') as stream:
        stream.write(result)
    del result
    events = event_rows(Path(parent['path']))
    io.require(len(events) == fixture['observed_exact_events'] and events == event_rows(path),
               'Complete game event preservation required')
    tools = Toolset()
    verify = [str(tools.tool('demo-writer')), 'verify', str(path)]
    run = subprocess.run(verify, capture_output=True, check=True, text=True, timeout=360)
    tools.check_unchanged()
    io.require(all(io.pin(r['path']) == r for r in (fixture_ref, model_ref, geometry_ref, native_ref, log_ref,
                                                   window_ref, window_audit, ids_ref))
               and pin_demo(parent['path']) == parent, 'Preparation inputs changed')
    candidate = pin_demo(path)
    io.require(candidate['sha256'] == wi['output_sha256'], 'Written candidate changed')
    report = dict(schema='independent-nuke-model-registrations.2000947.v1', producer=io.pin(__file__),
                  fixture=fixture_ref, parent=parent, candidate=candidate, applied_weapon_paths=len(weapons),
                  applied_window_paths=windows, physical_frames_changed=frames, all_other_frames_byte_exact=True,
                  events_preserved=len(events), model_availability=model_ref, geometry_comparison=geometry_ref,
                  window_typed_proof=window_ref, window_audit=window_audit, window_ids=ids_ref,
                  parent_traversal=native_ref, parent_netcon=log_ref, rewrites=[we, wi],
                  writer_verify=dict(command=verify, output=run.stdout[-2000:], exit_code=run.returncode),
                  native_pending=True, conversion_qualified=False, promoted=False)
    output = args.out/'result.json'
    with output.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(output), weapon_paths=len(weapons), window_paths=windows, candidate=candidate)))


if __name__ == '__main__':
    main()
