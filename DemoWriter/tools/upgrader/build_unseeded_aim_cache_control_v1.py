"""Change only the cache ID at the first dependent publication of the r22 trial."""
import argparse
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_external_player_state_v1 import class_id
from .build_continuous_aim_cache_probe_v1 import restored_poses
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('probe', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--unseeded-id', required=True, type=int, choices=range(1, 64))
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    probe_ref, probe = document(args.probe)
    io.require(probe['schema'] == 'continuous-r22-aim-cache-probe.2000947.v1'
               and args.unseeded_id != probe['cache_id'], 'Distinct unused diagnostic ID required')
    ref = probe['candidate']
    source = Path(ref['path'])
    io.require(pin_demo(source) == ref, 'Exact high1 probe required')
    tick = probe['first_dependent_publication']
    row = probe['witnesses'][str(tick)]
    after = probe['witnesses'][str(tick+1)]
    io.require(row['recipe_version'] == after['recipe_version'] == 65538
               and row['witnesses_prior_pose_read'], 'Bound cache-dependent recipe required')
    context = probe['target_context']
    topology = bytes.fromhex(row['topology'])
    payload = bytes.fromhex(row['output'])
    decoded = decode(topology, payload, context)
    slot_field, = [entry for entry in decoded['payload']['fields'] if entry['name'].endswith('.aim.member70.raw6')]
    io.require(slot_field['raw'] == probe['cache_id'], 'The dependent recipe must select the seeded slot')
    slot_field['raw'] = args.unseeded_id
    modified = encode_fields(decoded['payload'])
    io.require(int.from_bytes(payload, 'little') ^ int.from_bytes(modified, 'little')
               == (probe['cache_id'] ^ args.unseeded_id) << slot_field['offset'],
               'Precisely the six-bit Aim cache field may change')
    restored = bytes.fromhex(after['output'])
    cid = class_id(source.read_bytes(), 'CCSPlayerPawn')
    actor = probe['actor']
    pawn = actor['pawn']
    serial = actor['pawn_wire'] >> 14
    indices = tuple(index for index, (a, b) in enumerate(zip(payload, modified, strict=True)) if a != b)
    writes = []
    for label, values in ((tick, modified), (tick + 1, restored)):
        for i in indices:
            if i < len(values):
                writes.append(dict(tick=label, entity_index=pawn, class_id=cid, serial=serial,
                                   field_path=[9, 33, i], value=dict(type='u32', value=values[i])))
    writers = [item for item in probe['dependencies']
               if Path(item['path']).name == 'schedule-entity-fields-indexed.exe']
    writer, = writers
    io.require(io.pin(writer['path']) == writer, 'Exact reviewed indexed writer required')
    args.out.mkdir()
    schedule = args.out/'schedule.json'
    with schedule.open('x', encoding='utf8') as stream:
        json.dump(dict(writes=writes), stream)
    target = args.out/'candidate.dem'
    run = subprocess.run([writer['path'], '--replace-existing-delta-writes', str(source), str(schedule), str(target)],
                          capture_output=True, timeout=180)
    (args.out/'scheduler.log').write_bytes(run.stdout + run.stderr)
    run.check_returncode()
    tools = Toolset()
    _, roles = document(Path(probe['base_role_audit']['path']))
    _, original = document(Path(roles['original']['path']))
    last = original['clock'][-1]['label']
    raw_base = args.out/'temporary-base-pose.csv'
    raw_target = args.out/'temporary-output-pose.csv'
    for demo, path in [(source, raw_base), (target, raw_target)]:
        subprocess.run([str(tools.tool('demo-writer')), 'pose', str(demo), '--entity', str(pawn),
                        '--from', '1', '--to', str(last), '--output', str(path)],
                       check=True, capture_output=True, timeout=180)
    expected = dict(tick=tick, pawn=pawn, serial=serial, slot=row['slot'], topology=topology, payload=modified)
    post = restored_poses(raw_base, raw_target, {tick: expected}, tick+1)
    checks = audit(tools, source, target, [expected], class_id=cid, target_version=65538,
                   scopes=[(pawn, tick, tick+1)], last_tick=last, out=args.out)
    tools.check_unchanged()
    io.require(pin_demo(source) == ref and io.pin(args.probe) == probe_ref and io.pin(writer['path']) == writer,
               'Cache-control inputs changed')
    report = dict(schema='first-read-unseeded-aim-cache-control.2000947.v1', producer=io.pin(__file__),
                  probe=probe_ref, source=ref, candidate=pin_demo(target), actor=actor, context=context,
                  label=tick, restored_at=tick+1, seed_id=probe['cache_id'], read_cache_id=args.unseeded_id,
                  topology=topology.hex(), payload=modified.hex(), complete_post_restore_pose_rows=post,
                  checks=checks, temporary_files=[io.pin(path) for path in (raw_base, raw_target, schedule)]
                                                  + [checks['temporary_query']],
                  native_cache_control_qualified=False, conversion_qualified=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), candidate=report['candidate'], label=tick,
                          seeded=probe['cache_id'], read=args.unseeded_id)))


if __name__ == '__main__':
    main()
