"""Hold the stock resource table and common task fields fixed for a version A/B."""

import argparse
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .apply_bounded_timing_timeline_v1 import check_envelope
from .audit_body_aim_candidate_v1 import audit, B
from .audit_external_player_state_v1 import class_id
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_r22_braking_probes_v1 import MAP_SHA256
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


SOURCE_SHA256 = '99256F20F7E62D3E5ACA4B0DD0B7E6532BCD4E744FDA89236BB2291F43ADE002'
HIGH_ONLY = frozenset(('aim.member8c.raw8', 'aim.member90.raw8', 'aim.member95.raw3',
                       'aim.member96.raw5', 'aim.member70.raw6', 'aim.member94.raw1'))
FIRST, TAKEOFF, RESTORE, LAST = 1210, 1213, 1214, 2160
POSITIVE_PHASE_SHIFT = 8192
PROBE_ROLES = ('65538', '2', '2-phase', '65539-phase', '65539-draw')


def project(topology, payload, context, version, *, phase_control=False, draw_control=False):
    source = decode(topology, payload, dict(context, recipe_version=65539))
    stream = source['payload']
    fields, removed, offset = [], [], 0
    for field in stream['fields']:
        if version == 2 and field['name'].partition('.')[2] in HIGH_ONLY:
            removed.append(field)
            continue
        fields.append(dict(field, offset=offset))
        offset += field['width']
    io.require(len(removed) == (6 if version == 2 else 0), 'One complete AimCS extension required')
    projected = dict(stream, fields=fields, consumed_bits=offset,
                     opaque_tail_bits=stream['byte_count'] * 8 - offset)
    edited = encode_fields(projected)
    reread = decode(topology, edited, dict(context, recipe_version=version))
    io.require(reread['payload'] == projected and reread['topology'] == source['topology'],
               'Common fields, topology, encoded size or opaque tail differ')
    io.require((version in (65538, 65539) and edited == payload) or
               (version == 2 and stream['consumed_bits'] - offset == 31),
               'Diff exceeds the selected recipe-version change')
    if phase_control:
        samplers = {f['name']: f for f in fields if f['name'].startswith(('task0.', 'task1.'))}
        io.require([samplers[f'task{n}.sample.resource_index']['raw'] for n in (0, 1)] == [996, 530],
                   'Expected northeast run and walk clips for phase control')
        for n in (0, 1):
            field = samplers[f'task{n}.sample.normalized_time_raw16']
            field['raw'] = (field['raw'] + POSITIVE_PHASE_SHIFT) % 65536
    if draw_control:
        values = {field['name']: field for field in fields}
        draw, = [field for field in fields if field['name'].endswith('.sample.resource_index') and field['raw'] == 581]
        phase = values[draw['name'].partition('.')[0] + '.sample.normalized_time_raw16']
        io.require(phase['raw'] > 32768, 'Expected active AWP draw sampler near its end')
        phase['raw'] = 0
    if phase_control or draw_control:
        edited = encode_fields(projected)
        io.require(decode(topology, edited, dict(context, recipe_version=version))['payload'] == projected,
                   'Phase control stream differs')
    return edited, removed, source


def build(recording, writer_path, writer_sha256, out, *, roles=('65538', '2')):
    fresh_directory(out)
    receipt_ref, receipt = io.document(recording)
    source = pin_demo(receipt['recorded_demo']['path'])
    io.require(source == receipt['recorded_demo'] and source['sha256'] == SOURCE_SHA256 and
               receipt['state'] == 'observations_collected' and receipt['owned_process_closed'],
               'Exact closed genuine AWP control required')
    local = receipt['local_player']
    pawn, handle = local['pawn_index'], local['pawn_wire_handle']
    serial = handle >> 14
    map_ref, map_doc = io.document(DEFAULT_PROFILE)
    writer = io.pin(writer_path)
    io.require(writer['sha256'] == writer_sha256 and map_ref['sha256'] == MAP_SHA256,
               'Reviewed scheduler and recorded table reference required')
    mapping = ResourceIndexMap(map_doc)
    context = mapping.context(65539)
    tools = Toolset()
    demo = Path(source['path'])
    data = demo.read_bytes()
    cid = class_id(data, 'CCSPlayerPawn')
    io.require(max(f[2] for f in B.wire.frames(data) if f[2] != 0xffffffff) == LAST,
               'Unexpected stock span')
    out.mkdir()
    export = out / 'pose.csv'
    subprocess.run([str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(pawn),
                    '--from', str(FIRST - 1), '--to', str(RESTORE + 1), '--output', str(export)],
                   check=True, capture_output=True, timeout=60)
    with export.open(newline='', encoding='utf8') as stream:
        rows = list(csv.DictReader(stream))
    labels = list(range(FIRST - 1, RESTORE + 2))
    io.require([int(r['tick']) for r in rows] == labels and
               all(r['life_state'] == '0' and int(r['flags']) & 1 == (tick < TAKEOFF)
                   for tick, r in zip(labels, rows, strict=True)), 'Exact living run-up and takeoff required')
    expected = [dict(tick=tick, pawn=pawn, serial=serial, slot=int(r['slot']), version=65539,
                     topology=bytes.fromhex(r['topology_hex']), payload=payload_bytes(r))
                for tick, r in zip(labels, rows, strict=True)]
    query = out / 'original-versions.json'
    query.write_text(json.dumps(dict(queries=[dict(tick=tick, entity_id=pawn, class_id=cid,
        serial=serial, field_paths=[[9, 35]]) for tick in labels])), encoding='utf8')
    versions = json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),
                                                  source['path'], str(query)], timeout=60))
    io.require(sorted((r['tick'], r['serial'], r['value']) for r in versions) ==
               [(tick, serial, 'I32(65539)') for tick in labels], 'Original typed stock version differs')
    probes = {}
    for role in roles:
        phase_control = role.endswith('-phase')
        draw_control = role.endswith('-draw')
        version = int(role.partition('-')[0])
        folder = out / role
        folder.mkdir()
        targets, writes, differences = [], [], []
        for r in expected:
            tick, old = r['tick'], r['payload']
            if tick < FIRST or tick > RESTORE:
                targets.append(r)
                continue
            if tick < RESTORE:
                edited, removed, parsed = project(r['topology'], old, context, version,
                                                  phase_control=phase_control, draw_control=draw_control)
                samples = [dict(index=f['raw'], name=mapping.resource_name(f['raw'], 65539))
                           for f in parsed['payload']['fields'] if f['name'].endswith('.sample.resource_index')]
                differences.append(dict(tick=tick, samples=samples, removed_fields=removed,
                                        original_tail_bits=parsed['payload']['opaque_tail_bits']))
                resident_version = version
            else:
                edited, resident_version = old, 65539
            targets.append(dict(r, payload=edited, version=resident_version))
            common = dict(tick=tick, entity_index=pawn, class_id=cid, serial=serial)
            writes.append(dict(common, field_path=[9, 35], value=dict(type='i32', value=resident_version)))
            if version == 2 or phase_control or draw_control:
                prior_bytes = old if tick == FIRST else None
                writes.extend(dict(common, field_path=[9, 33, i], value=dict(type='u32', value=byte))
                              for i, byte in enumerate(edited) if prior_bytes is None or byte != prior_bytes[i])
        schedule = folder / 'schedule.json'
        schedule.write_text(json.dumps(dict(writes=writes), indent=2) + '\n', encoding='utf8')
        candidate = folder / 'candidate.dem'
        run = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                              source['path'], str(schedule), str(candidate)],
                             capture_output=True, text=True, timeout=90)
        (folder / 'scheduler.log').write_text(run.stdout + run.stderr, encoding='utf8')
        run.check_returncode()
        checks = audit(tools, demo, candidate, targets, class_id=cid, target_version=version,
                       scopes=[(pawn, FIRST, RESTORE)], last_tick=LAST, out=folder)
        checks['envelope'] = check_envelope(demo, candidate, FIRST)
        probes[role] = dict(candidate=pin_demo(candidate), schedule=io.pin(schedule),
                            checks=checks, changes=differences,
                            sampler_phase_offset=POSITIVE_PHASE_SHIFT if phase_control else 0,
                            draw_phase_override=0 if draw_control else None)
    tools.check_unchanged()
    io.require(pin_demo(demo) == source and io.pin(writer_path) == writer and io.pin(recording) == receipt_ref
               and io.pin(DEFAULT_PROFILE) == map_ref, 'Diagnostic inputs changed')
    return dict(schema='stock-recipe-version-ab.v1', source=source, recording=receipt_ref, writer=writer,
                map_reference=map_ref, stock_context=context, producer=io.pin(__file__), pawn=pawn,
                pawn_wire_handle=handle, first=FIRST, takeoff=TAKEOFF, restore=RESTORE, probes=probes)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('recording', 'writer', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--writer-sha256', required=True)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--positive-only', action='store_true')
    modes.add_argument('--roles', nargs='+', choices=PROBE_ROLES)
    args = parser.parse_args()
    report = build(args.recording, args.writer, args.writer_sha256, args.out,
                   roles=('2-phase',) if args.positive_only else args.roles or ('65538', '2'))
    (args.out / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
