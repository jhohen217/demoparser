"""Remove verified unused legacy precache registrations from the independent Nuke match."""

import argparse
import json
from pathlib import Path
import subprocess

from replace_resource_manifest_paths import manifest_inventory, repair

from .audit_nuke_precache_dependencies_v1 import ARCHIVES, directory, io
from .build_nuke_unused_effect_registrations_v1 import CASING, SCRIPT, script_manifest
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ('dependency-audit', 'typed-model-audit', 'out'):
        parser.add_argument('--'+option, type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    dep_ref, dependencies = io.document(args.dependency_audit)
    model_ref, models = io.document(args.typed_model_audit)
    io.require(dependencies['schema'] == 'independent-nuke-legacy-dependencies.2000947.v1'
               and models['schema'] == 'independent-nuke-legacy-model-audit.2000947.v1'
               and dependencies['candidate'] == models['source']
               and dependencies['construction'] == models['construction'], 'Independent audits differ')
    parent = models['source']
    typed_ref, typed = io.document(models['typed_use']['path'])
    ids_ref, ids = io.document(models['ids']['path'])
    io.require(typed_ref == models['typed_use'] and ids_ref == models['ids']
               and typed['candidate_ids_sha256'] == ids_ref['sha256']
               and typed['source_demo_sha256'] == parent['sha256'] and not typed['matches'],
               'Every removed model must have zero typed references in this demo')
    model_paths = set(ids['candidate_path_resource_ids'])
    target_paths = model_paths | {CASING, SCRIPT}
    incoming = dependencies['dependency_census']['warned_reference_parents']
    io.require(len(model_paths) == 22 and target_paths == {p.removesuffix('_c') for p in incoming}
               and not any(incoming.values()) and not dependencies['legacy_casing_identity_uses']
               and not any(dependencies['literal_matches_outside_compressed_manifests'].values()),
               'Legacy paths still have recorded or static uses')
    effects = dependencies['particle_identity_uses']
    ops = {(row['wrapped'], row['operation'], tuple(row['shape'])) for row in dependencies['particle_operations']}
    io.require(ops == {(False, 0, (4,)), (False, 5, (12,))}
               and effects and all(row['operation'] == 0 and len(row['installed_paths']) == 1 for row in effects),
               'All recorded particle messages must be classified')
    prior_ref, prior = io.document(dependencies['r22_effect_probe']['path'])
    io.require(prior_ref == dependencies['r22_effect_probe']
               and prior['old_lump']['has_script_path'] and prior['old_lump']['has_enable_wingman']
               and not prior['installed_lump']['has_script_path']
               and not prior['installed_lump']['has_enable_wingman']
               and prior['installed_lump']['has_wingman_intro'], 'Exact Wingman map comparison required')
    io.require(all(directory(io.GAME/path)[0] == dependencies['ondisk'][key] for key, path in ARCHIVES.items())
               and prior['installed_lump']['vpk'] == dependencies['ondisk']['map'],
               'Installed map or particle/model indices changed')
    data = read_demo(parent['path'])
    rows = manifest_inventory(data)
    signon, = (row for row in rows if CASING in row['paths'])
    spawn, = (row for row in rows if SCRIPT in row['paths'])
    io.require((signon['command'], signon['network_type'], signon['tick']) == (8, 40, 0xffffffff)
               and (spawn['command'], spawn['network_type']) == (15, 8)
               and script_manifest(data, spawn) == dependencies['spawn_group'],
               'Manifest context changed')
    signon_remove = model_paths | {CASING}
    first, change_a = repair(data, {}, parent['sha256'], signon['manifest_sha256'], remove=signon_remove)
    del data
    result, change_b = repair(first, {}, change_a['output_sha256'], spawn['manifest_sha256'], remove=[SCRIPT])
    del first
    changes = [signon['frame_index'], spawn['frame_index']]
    io.require(change_a['changed_frames'] + change_b['changed_frames'] == changes,
               'Only the audited sign-on and spawn-group frames may change')
    for before, after in zip(rows, manifest_inventory(result), strict=True):
        io.require(after['paths'] == [path for path in before['paths'] if path not in target_paths]
                   and all(after[k] == before[k] for k in ('frame_index', 'command', 'tick', 'network_type', 'message_index')),
                   'Unrelated registrations changed')
    args.out.mkdir()
    output = args.out/'candidate.dem'
    with output.open('xb') as stream:
        stream.write(result)
    del result
    events = event_rows(Path(parent['path']))
    io.require(event_rows(output) == events, 'Game events changed')
    tools = Toolset()
    cmd = [str(tools.tool('demo-writer')), 'verify', str(output)]
    check = subprocess.run(cmd, capture_output=True, check=True, text=True, timeout=360)
    tools.check_unchanged()
    io.require(all(io.pin(r['path']) == r for r in (dep_ref, model_ref, typed_ref, ids_ref, prior_ref))
               and pin_demo(parent['path']) == parent, 'Preparation inputs changed')
    candidate = pin_demo(output)
    io.require(candidate['sha256'] == change_b['output_sha256'], 'Written candidate changed')
    report = dict(schema='independent-nuke-legacy-precache.2000947.v1', producer=io.pin(__file__),
                  parent=parent, candidate=candidate, dependency_audit=dep_ref, typed_model_audit=model_ref,
                  removed_compiled_paths=sorted(p+'_c' for p in target_paths), changed_frames=changes,
                  rewrites=[change_a, change_b], all_other_frames_byte_exact=True, events_preserved=len(events),
                  structural_check=dict(command=cmd, exit_code=check.returncode, output=check.stdout[-2000:]),
                  native_pending=True, conversion_qualified=False, promoted=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), candidate=candidate, removed=len(target_paths))))


if __name__ == '__main__':
    main()
