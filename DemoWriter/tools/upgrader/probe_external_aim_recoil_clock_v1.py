"""Isolate external-converter Aim response to each recorded recoil clock."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from .audit_external_body_angle_task_changes_v1 import typed
from .audit_external_player_state_v1 import class_id
from .checkpoint_field_observations_v1 import reconcile
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import EXE_SHA, event_rows, normalize_opening, wire
from .numeric_report_io_v1 import document
from .probe_external_motion_dependency_v1 import snapshot
from .source_aim_values_v1 import source_angles
from .source_state_deltas_v1 import expand
from .task_resource_index_map_v2 import ResourceIndexMap


# From the pinned whole-file mismatch audit. Both cohorts include active
# recoil and end with an explicit return to the unmodified source clock.
WINDOWS = {213: (3287, 3294), 302: (3865, 3872)}
ROLES = {'aim_clock': 'm_aimPunchTickBase', 'view_clock': 'm_nCsViewPunchAngleTick'}


def read_fields(demo, reader, out, actors, query_refs):
    frames = list(wire.frames(demo.read_bytes()))
    checkpoint_labels = {frame[2] for frame in frames if frame[1] & ~64 == 13}
    cid = class_id(demo.read_bytes(), 'CCSPlayerPawn')
    result = {}
    for pawn, (start, stop) in WINDOWS.items():
        wire_handle = actors[pawn]['pawn_wire']
        labels = list(range(start - 1, stop + 2))
        for offset in range(0, len(labels), 4):
            path = out/f'query-{len(query_refs):03}.json'
            queries = [dict(tick=label, entity_id=pawn, class_id=cid, serial=wire_handle >> 14, field_paths=[])
                       for label in labels[offset:offset + 4]]
            with path.open('x', encoding='utf8') as stream:
                json.dump(dict(queries=queries), stream)
            query_refs.append(io.pin(path))
            raw = subprocess.check_output([reader['path'], str(demo), str(path)], timeout=180)
            io.require(len(raw) < 16*1024**2, 'Bounded resident reader response required')
            rows, _ = reconcile(json.loads(raw), checkpoint_labels)
            for row in rows:
                key = (pawn, row['tick'], tuple(row['field_path']))
                io.require(key not in result and row['entity_id'] == pawn and row['class_id'] == cid
                           and row['serial'] == wire_handle >> 14, 'Unique resident lifetime required')
                result[key] = {name: value for name, value in row.items()
                               if name not in ('source_frame_ordinal', 'source_frame_command')}
        io.require({label for actor, label, _ in result if actor == pawn} == set(labels),
                   'All target labels including both boundaries required')
    return result


def recipe_axes(rows, mapping):
    states = {}
    grouped = {}
    for (pawn, label, _), row in rows.items():
        grouped.setdefault((pawn, label), []).append(row)
    for key, fields in grouped.items():
        recipe = snapshot(fields, mapping)
        aim, = [task for task in recipe['decoded']['tasks'] if task['type_id'] == 14]
        values = {field['name']: field['raw'] for field in recipe['decoded']['payload']['fields']}
        prefix = f"task{aim['index']}.aim."
        states[key] = dict(header=values['header'], yaw=values[prefix + 'member74.raw16'],
                           pitch=values[prefix + 'member78.raw16'], topology=recipe['topology_hex'],
                           payload=recipe['payload_hex'])
    return states


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('phase-audit', 'writer', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--writer-sha256', required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    phase_ref, phase = document(args.phase_audit)
    audit_ref, audit = document(Path(phase['recipe_audit']['path']))
    rebuild_ref, rebuild = document(Path(audit['rebuild']['path']))
    original_ref, original = document(Path(audit['original']['path']))
    encoded_ref, encoded = document(Path(audit['encoded']['path']))
    io.require(audit_ref == phase['recipe_audit'] and (rebuild_ref, original_ref, encoded_ref)
               == (audit['rebuild'], audit['original'], audit['encoded'])
               and audit['all_living_recipes_byte_exact'], 'Exact rebuilt body and source roles required')
    reader = original['packet_reader']
    writer = io.pin(args.writer)
    exe = io.ROOT/'cs2-demo-upgrade-0.2.1.exe'
    converter = io.pin(exe)
    source = encoded['converted_source']
    baseline = rebuild['runs']['converted_body']['output']
    io.require(io.pin(reader['path']) == reader and writer['sha256'] == args.writer_sha256.upper()
               and converter['sha256'] == EXE_SHA and pin_demo(source['path']) == source
               and pin_demo(baseline['path']) == baseline, 'Exact toolchain and source/baseline DEMs required')
    actors = {entry['actor']['pawn']: entry['actor'] for entry in original['actors']}
    clocks = [(item['label'], item['server_tick']) for item in original['clock']]
    clock = dict(clocks)
    angle_states = {}
    for pawn, (start, stop) in WINDOWS.items():
        for role, parent in [('old', original), ('body', encoded)]:
            ref, = [item['catalog'] for item in parent['actors'] if item['actor'] == actors[pawn]]
            actual, catalog = document(Path(ref['path']))
            io.require(actual == ref, 'Exact input angle catalog required')
            for label, _, values in expand(catalog['records'], clocks):
                if start - 1 <= label <= stop + 1:
                    angle_states.setdefault((pawn, label), {})[role] = values
    args.out.mkdir()
    queries = []
    source_path = Path(source['path'])
    source_events = event_rows(source_path)
    before = read_fields(source_path, reader, args.out, actors, queries)
    mapping = ResourceIndexMap.current()
    base_axes = recipe_axes(read_fields(Path(baseline['path']), reader, args.out, actors, queries), mapping)
    source_frames = list(wire.frames(source_path.read_bytes()))
    variants = {}
    for role, name in ROLES.items():
        field_path = tuple(original['fields'][name]['path'])
        writes = []
        expected = {}
        for pawn, (start, stop) in WINDOWS.items():
            for label in range(start, stop + 2):
                row = before[pawn, label, field_path]
                original_value = typed(row['value'], 'I32')
                # Age the same angle/velocity inputs out without changing them.
                value = clock[label] - 512 if label <= stop else original_value
                expected[pawn, label, field_path] = value
                writes.append(dict(tick=label, entity_index=pawn, class_id=row['class_id'], serial=row['serial'],
                                   field_path=list(field_path), value=dict(type='i32', value=value)))
        schedule = args.out/f'{role}-schedule.json'
        with schedule.open('x', encoding='utf8') as stream:
            json.dump(dict(writes=writes), stream, indent=2)
        variant = args.out/f'{role}-source.dem'
        run = subprocess.run([writer['path'], '--replace-existing-delta-writes', str(source_path),
                              str(schedule), str(variant)], capture_output=True, timeout=180)
        (args.out/f'{role}-writer.log').write_bytes(run.stdout + run.stderr)
        io.require(run.returncode == 0, 'Clock writer failed: ' + role)
        after = read_fields(variant, reader, args.out, actors, queries)
        io.require(after.keys() == before.keys(), 'Original resident paths changed')
        changes = []
        for key, left in before.items():
            right = after[key]
            if key in expected:
                io.require(typed(right['value'], 'I32') == expected[key], 'Exact clock write readback required')
                if left != right:
                    changes.append(dict(pawn=key[0], label=key[1], before=left['value'], after=right['value']))
            else:
                io.require(left == right, 'Unexpected non-clock source resident change')
        new_frames = list(wire.frames(variant.read_bytes()))
        io.require([(x[1] & ~64, x[2]) for x in new_frames] == [(x[1] & ~64, x[2]) for x in source_frames],
                   'Source physical frame identities changed')
        allowed = {label for _, label, _ in expected}
        io.require({x[2] for x, y in zip(source_frames, new_frames, strict=True) if x[4] != y[4]} <= allowed
                   and event_rows(variant) == source_events, 'Source frame clock or event parity failed')
        prepared, normalization = normalize_opening(variant.read_bytes())
        prep = args.out/f'{role}-prepared.dem'
        prep.write_bytes(prepared)
        converted = args.out/f'{role}-converted.dem'
        done = subprocess.run([str(exe), 'upgrade', str(prep), '-o', str(converted), '--threads', '4',
                               '--full-check', '-v'], cwd=args.out, capture_output=True, timeout=1200)
        (args.out/f'{role}-converter.log').write_bytes(done.stdout + done.stderr)
        io.require(done.returncode == 0 and event_rows(converted) == source_events, 'External conversion parity failed')
        axes = recipe_axes(read_fields(converted, reader, args.out, actors, queries), mapping)
        results = []
        counts = Counter()
        for key, observed in axes.items():
            pawn, label = key
            start, stop = WINDOWS[pawn]
            base = base_axes[key]
            source_eye = angle_states[key]['old']['m_angEyeAngles']
            converted_body = angle_states[key]['body']['body_rotation']
            raw_eye = source_angles(source_eye, converted_body)
            io.require(observed['header'] == base['header'] == clock[label], 'Output recipe publication clock changed')
            if start <= label <= stop:
                counts['tested'] += 1
                counts['pitch_changed'] += observed['pitch'] != base['pitch']
                counts['yaw_changed'] += observed['yaw'] != base['yaw']
                counts['pitch_within_one_raw_eye'] += abs(observed['pitch'] - raw_eye['member78_raw16']) <= 1
                counts['baseline_within_one_raw_eye'] += abs(base['pitch'] - raw_eye['member78_raw16']) <= 1
            results.append(dict(pawn=pawn, label=label, baseline=base, converted=observed, raw_eye=raw_eye))
        variants[role] = dict(field=name, source=pin_demo(variant), prepared=pin_demo(prep),
                              converted=pin_demo(converted), schedule=io.pin(schedule), normalization=normalization,
                              source_clock_changes=changes, counts=dict(counts), results=results)
        print(json.dumps(dict(role=role, **counts)), flush=True)
    io.require(all(io.pin(ref['path']) == ref for ref in (phase_ref, audit_ref, rebuild_ref, original_ref, encoded_ref,
                                                        reader, writer, converter))
               and pin_demo(source['path']) == source and pin_demo(baseline['path']) == baseline,
               'Diagnostic inputs changed')
    result = dict(schema='external-aim-recoil-clock-probe.v1', producer=io.pin(__file__),
                  phase_audit=phase_ref, source=source, baseline=baseline, reader=reader, writer=writer,
                  converter=converter, variants=variants, windows=WINDOWS, events_exact=len(source_events),
                  temporary_queries=queries, conversion_qualified=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path))))


if __name__ == '__main__':
    main()
