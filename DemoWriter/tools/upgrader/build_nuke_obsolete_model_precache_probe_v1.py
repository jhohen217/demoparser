"""Build an r22 control omitting only unreferenced legacy model registrations."""

import argparse
import json
from pathlib import Path
import subprocess

from replace_resource_manifest_paths import manifest_inventory, repair
from tools.source2_resource_id import resource_id

from .audit_nuke_precache_dependencies_v1 import ARCHIVES, directory
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--audit', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    audit_ref, audit = io.document(args.audit)
    io.require(audit['schema'] == 'nuke-manifest-resource-dependency-audit.v1',
               'Current manifest and dependency audit required')
    demo = audit['demo']
    io.require(pin_demo(demo['path']) == demo, 'Audited parent changed')
    io.require(all(directory(io.GAME/name)[0] == audit['installed_indices'][key]
                   for key, name in ARCHIVES.items()), 'Audited archive index changed')
    warning_rows = [row for row in audit['warning_rows'] if not row['shared_with_genuine']
                    and row['path'].startswith('models/weapons/') and row['path'].endswith('.vmdl_c')]
    paths = sorted(row['path'] for row in warning_rows)
    incoming = audit['dependency_census']['warned_reference_parents']
    io.require(len(paths) == len(set(paths)) == 22
               and all(not row['present_in'] and not incoming[row['path']] and len(row['manifest_locations']) == 1
                       for row in warning_rows), 'Exact 22 obsolete model registrations required')
    frames = {(m['manifest_sha256'], m['frame_index'], m['network_type'], m['command'], m['tick'])
              for row in warning_rows for m in row['manifest_locations']}
    (manifest_sha, target_index, network, command, tick), = frames
    io.require((network, command, tick) == (40, 8, 0xffffffff), 'Sign-on precache only')
    keys = {path.removesuffix('_c') for path in paths}
    args.out.mkdir()
    ids = args.out/'model-ids.json'
    ids.write_text(json.dumps(dict(candidate_path_resource_ids={
        p: f'0x{resource_id(p):016X}' for p in sorted(keys)}), indent=2)+'\n', encoding='utf8')
    tools = Toolset()
    typed_audit = args.out/'typed-model-use.json'
    subprocess.run([str(tools.tool('audit-typed-resource-handles')), demo['path'],
                    str(ids), str(typed_audit)], check=True, capture_output=True, timeout=600)
    typed_ref, typed = io.document(typed_audit)
    io.require(typed['source_demo_sha256'] == demo['sha256']
               and typed['exporter_sha256'] == tools.receipt()['tools']['audit-typed-resource-handles']['sha256']
               and typed['candidate_resource_paths'] == len(paths) and not typed['matches'],
               'Whole-demo typed-use check failed')
    data = read_demo(demo['path'])
    result, rewrite = repair(data, {}, demo['sha256'], manifest_sha, remove=keys)
    receipt, = rewrite['manifest_receipts']
    io.require(rewrite['changed_frames'] == [target_index] and receipt['protobuf_tag'] == 20,
               'Only the selected sign-on manifest may change')
    before, after = manifest_inventory(data), manifest_inventory(result)
    for old, new in zip(before, after, strict=True):
        expected = [path for path in old['paths'] if path not in keys]
        io.require(new['paths'] == expected and
                   all(old[field] == new[field] for field in
                       ('frame_index', 'command', 'tick', 'network_type', 'message_index')),
                   'Unrelated manifest records changed')
    tools.check_unchanged()
    io.require(pin_demo(demo['path']) == demo and io.pin(args.audit) == audit_ref, 'Inputs changed')
    candidate = args.out/'candidate.dem'
    with candidate.open('xb') as stream:
        stream.write(result)
    candidate_ref = pin_demo(candidate)
    io.require(candidate_ref['sha256'] == rewrite['output_sha256'], 'Probe output changed')
    report = dict(schema='r22-obsolete-model-precache-probe.v1', producer=io.pin(__file__), parent=demo,
                  dependency_audit=audit_ref, typed_model_use=typed_ref, ids=io.pin(ids),
                  candidate=candidate_ref, removed_compiled_paths=paths,
                  retained_sign_on_records=receipt['resources']-len(paths), rewrite=rewrite,
                  all_other_demo_frames_byte_exact=True, native_test_pending=True,
                  general_removal_safety_qualified=False, conversion_qualified=False, promoted=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), candidate=candidate_ref, removed=len(paths))))


if __name__ == '__main__':
    main()
