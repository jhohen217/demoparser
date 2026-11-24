"""Restore the third-person movement render gate from recorded player commands."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import mmap
from pathlib import Path
import subprocess

from .. import augment_movement_schema
from .apply_bounded_timing_timeline_v1 import check_envelope, retire, schedule_row
from .apply_grounded_fade_cohort_v1 import dump
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, legacy_build, one_field, payload, read_header, recorded_map, wire
from .extract_legacy_action_intents_v1 import serializer_paths
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups
from .validate_light_probe_binding_v1 import main as check_light_probes


PAWN = 'CCSPlayerPawn'
MARKER = augment_movement_schema.FIELD
FIELDS = ('m_hController', 'm_lifeState', 'm_iHealth', 'm_hActiveWeapon')
NO_CONTROLLER = {'U32(0)', 'U32(16777215)', 'U32(4294967295)'}
BUILD = 'render-marker-command-inspector-build-v1/release/'
TOOLS = {
    'inspector': (BUILD + 'inspect-ordered-entity-lifecycle.exe',
                  'FF672BEF5C7C06DA3925F948CA229064D0520137080DD170B6B695A2A81F7811'),
    'writer': (BUILD + 'schedule-entity-fields-indexed.exe',
               '7694BA2DBB620EAD6B86E58952A9AEE485A7C6A51BDA8EB1BF0865C182B8A0AC'),
    'schema': ('cargo-network-reader-v1/release/demo-writer.exe',
               '491EA220D004EE3143D7B46677A659D3FD798C462E8BE87D60A70205076E2C30'),
    'resident': ('compact-body-vector-writer-2000948-v1/target/release/stream-resident-entity-fields.exe',
                 '3A1BC3C34FB9F779FCA5CDC0F21508B32B211A92B7111457D8347F25A203EBFD'),
}


def reviewed_tools():
    tools = {name: io.pin(io.SCRATCH / path) for name, (path, _) in TOOLS.items()}
    io.require(all(ref['sha256'] == TOOLS[name][1] for name, ref in tools.items()),
               'Reviewed render-gate tool binaries required')
    return tools


def inspect(tool, demo, *arguments):
    raw = subprocess.check_output([tool['path'], demo['path'], *arguments], timeout=240)
    io.require(0 < len(raw) <= 8 * 1024**2, 'Bounded lifecycle inspection required')
    return json.loads(raw)


def identity(row):
    return row['entity'], row['class_id'], row['serial']


def pawn_history(inspector, demo):
    report = inspect(inspector, demo, '--class', PAWN)
    io.require(report['schema'] == 'ordered-entity-lifecycle-class-DATA.v1' and report['class_name'] == PAWN,
               'Physical pawn lifecycle evidence required')
    rows = report['entries']
    positions = [(row['frame_ordinal'], row['message_ordinal'], row['entry_ordinal']) for row in rows]
    io.require(rows and all(a < b for a, b in zip(positions, positions[1:])) and
               not any(row['identity_conflict'] for row in rows), 'Unambiguous physical pawn lifetimes required')
    return rows


def pawn_creates(rows):
    return [row for row in rows if row['raw_decoder_class_name'] == PAWN and row['kind'] == 'create_or_reenter']


def frame_positions(demo, labels, clock_labels):
    positions = {}
    ticks = {}
    with (Path(demo['path']).open('rb') as file,
          mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data):
        for ordinal, row in enumerate(wire.frames(data)):
            key = row[1] & ~64, row[2]
            if key[0] in (7, 13) and key[1] in labels:
                io.require(key not in positions, f'Ambiguous physical packet at label {key[1]}')
                positions[key] = ordinal
                if key[0] == 7 and key[1] in clock_labels:
                    messages = wire.messages(one_field(payload(row), 3))
                    values = [value for tag, data, *_ in messages if tag == 4
                              for field, wire_type, value, _ in wire.fields(data) if (field, wire_type) == (1, 0)]
                    io.require(len(values) == 1, f'Missing or ambiguous network clock at {key[1]}')
                    ticks[key[1]] = values[0]
    return positions, ticks


def derive_plan(source_rows, receiver_rows, commands, source, receiver):
    source_creates, creates = pawn_creates(source_rows), pawn_creates(receiver_rows)
    roles = lambda rows: [(row['tick'], row['checkpoint'], identity(row)) for row in rows]
    io.require(roles(source_creates) == roles(creates) and creates,
               'The converted demo must preserve the original pawn create and seek-copy order')
    actors = {identity(row) for row in creates}
    source_lifetimes = {identity(row) for row in source_creates if not row['checkpoint']}
    witnesses = {}
    for generation in commands['generations']:
        row = generation['first_qualified_ordinary_witness']
        if row is not None and identity(row) in actors:
            actor = identity(row)
            io.require(row['positive_semantics_qualified'] and not row['checkpoint_baseline_dependent'] and
                       row['full_wire14'] == (actor[2] << 14) | actor[0] and actor not in witnesses,
                       'Unambiguous original command witness required')
            witnesses[actor] = row
    io.require(set(witnesses) == source_lifetimes == actors,
               'Every converted pawn lifetime needs an original ordinary command witness')
    clock_labels = {w['Packet'] + shift for w in witnesses.values() for shift in (0, 1)}
    labels = {row['tick'] for row in creates} | clock_labels
    _, original_ticks = frame_positions(source, clock_labels, clock_labels)
    frames, receiver_ticks = frame_positions(receiver, labels, clock_labels)
    io.require(original_ticks == receiver_ticks and set(original_ticks) == clock_labels,
               'Original and converted packet clocks differ at publication')
    starts = {}
    checks = {}
    create_writes = {}
    ordinary_writes = {}
    by_slot = defaultdict(list)
    for row in receiver_rows:
        if not row['checkpoint']:
            by_slot[row['entity']].append(row)
    for actor, witness in sorted(witnesses.items()):
        label = witness['Packet']
        prior, start = frames.get((7, label)), frames.get((7, label + 1))
        io.require(prior is not None and start is not None and prior < start,
                   f'Missing ordinary command and publication pair at {label}')
        for ordinal in (prior, start):
            lifecycle = [row for row in by_slot[actor[0]] if row['frame_ordinal'] <= ordinal]
            io.require(lifecycle and lifecycle[-1]['kind'] == 'create_or_reenter' and identity(lifecycle[-1]) == actor,
                       f'Publication crosses a pawn lifetime or leaves the PVS at {label}')
        starts[actor] = start
        checks[prior, 7, label, actor] = False
        checks[start, 7, label + 1, actor] = True
        ordinary_writes[start, 7, label + 1, actor] = True
    seen_creates = set()
    for row in creates:
        actor, label = identity(row), row['tick']
        ordinal, kind = row['frame_ordinal'], 13 if row['checkpoint'] else 7
        io.require(frames.get((kind, label)) == ordinal, 'Pawn create does not bind its physical packet')
        cell = ordinal, kind, label, actor
        io.require(cell not in seen_creates, 'Multiple pawn creates in one physical packet')
        seen_creates.add(cell)
        enabled = ordinal >= starts[actor]
        checks[cell] = enabled
        if enabled:
            create_writes[cell] = True
            ordinary_writes.pop(cell, None)
    for cells in (create_writes, ordinary_writes):
        io.require(len({(label, actor) for _, _, label, actor in cells}) == len(cells),
                   'Same-label duplicate writes cannot address separate physical copies')
    return dict(witnesses=witnesses, starts=starts, checks=checks,
                creates=create_writes, ordinary=ordinary_writes)


def audit_resident(demo, reader, cells, paths, out, name):
    query_path = out / (name + '-queries.jsonl')
    queries = sorted({(label, actor) for _, _, label, actor in cells})
    io.require(len({(label, actor[0]) for label, actor in queries}) == len(queries),
               'A single query label contains multiple generations of one pawn')
    with query_path.open('x', encoding='utf-8') as stream:
        write_query_groups(stream, (dict(tick=label, entity_id=entity, class_id=cls, serial=serial, field_paths=paths)
                                   for label, (entity, cls, serial) in queries))
    kinds = {'ordinary': 7, 'signon': 8, 'checkpoint': 13}
    rows = {}
    try:
        with closing(run([reader['path'], '--packet-roles', demo, query_path], out / (name + '-reader.log'),
                         timeout=300, decode=read_json_lines)) as stream:
            for row in stream:
                actor = row['entity_id'], row['class_id'], row['serial']
                cell = row['frame_index'], kinds[row['packet_role']], row['tick'], actor
                path = tuple(row['field_path'])
                key = cell, path
                io.require(key not in rows and path in paths, 'Unexpected duplicate resident field')
                rows[key] = row['value']
    finally:
        retire(query_path, out)
    io.require(all((cell, path) in rows for cell in cells for path in paths), 'Incomplete exact resident readback')
    return rows


def write_stage(before, output, writer, cells, marker, *, create_only):
    schedule = [schedule_row(label, (actor, marker), ('bool', True)) for _, _, label, actor in cells]
    out = output.parent
    name = 'create' if create_only else 'ordinary'
    path = out / (name + '-schedule.json')
    reference = dump(path, dict(writes=schedule))
    command = [writer['path'], *(['--create-only'] if create_only else []), before, path, output]
    result = subprocess.run(command, capture_output=True, timeout=420)
    log = out / (name + '-writer.log')
    log.write_bytes(result.stdout + result.stderr)
    io.require(result.returncode == 0 and result.stdout.startswith(f'applied {len(cells)} scheduled'.encode()),
               f'{name} writer failed or omitted edits. See {log}')
    frames = {ordinal: (kind, label) for ordinal, kind, label, _ in cells}
    changed, count = check_envelope(before, output, min(label for _, label in frames.values()), scheduled_frames=frames)
    return dict(schedule=reference, changed_frames=changed, frame_count=count, writes=len(cells), log=io.pin(log))


def build(source_path, receiver_path, reference_path, out, playback_evidence=None):
    fresh_directory(out)
    source, receiver, reference = (pin_demo(path) for path in (source_path, receiver_path, reference_path))
    original_header, header, modern = (read_header(ref['path']) for ref in (source, receiver, reference))
    io.require(legacy_build(original_header) and recorded_map(original_header) == 'de_nuke' and
               recorded_map(header) == recorded_map(modern) == 'de_nuke' and header[2] == modern[2] != original_header[2]
               and header.get(15) == original_header.get(15),
               'Aligned 14055/10231 Nuke source, converted receiver and current-format reference required')
    tools, toolset = reviewed_tools(), Toolset()
    paths = serializer_paths(tools['schema']['path'], receiver['path'], PAWN, (*FIELDS, MARKER))
    io.require(set(paths) == set(FIELDS), 'Receiver must have the four pawn fields and need the movement render gate')
    commands = inspect(tools['inspector'], source, '--command-minima')
    io.require(commands['schema'] == 'recorded-command-observed-minima-DATA.v1' and commands['decode_failures'] == 0,
               'Original ordinary command framing must decode without errors')
    plan = derive_plan(pawn_history(tools['inspector'], source), pawn_history(tools['inspector'], receiver),
                       commands, source, receiver)
    out.mkdir()
    schema, created, candidate = (out / name for name in ('schema.dem', 'create.dem', 'candidate.dem'))
    ready = False
    try:
        append = augment_movement_schema.write_graft(Path(receiver['path']), Path(reference['path']), schema)
        extended = serializer_paths(tools['schema']['path'], schema, PAWN, (*FIELDS, MARKER))
        marker = tuple(extended.pop(MARKER))
        io.require(extended == paths and marker[-1] == append['new_field_path_index'], 'Old typed paths changed')
        previous = schema
        steps = {}
        pending = [(name, name == 'creates') for name in ('creates', 'ordinary') if plan[name]]
        for index, (name, create_only) in enumerate(pending):
            destination = candidate if index + 1 == len(pending) else created
            steps[name] = write_stage(previous, destination, tools['writer'], plan[name], marker, create_only=create_only)
            io.require(steps[name]['frame_count'] == append['frame_count'], 'Edited demo frame count changed')
            retire(previous, out)
            previous = destination

        fields = tuple(tuple(paths[name]) for name in FIELDS)
        with ThreadPoolExecutor(max_workers=2) as pool:
            before = pool.submit(audit_resident, Path(receiver['path']), tools['resident'], plan['checks'], fields, out, 'before')
            after = pool.submit(audit_resident, candidate, tools['resident'], plan['checks'], fields + (marker,), out, 'after')
            baseline, repaired = before.result(), after.result()
        io.require({key: value for key, value in repaired.items() if key[1] != marker} == baseline,
                   'Controller, life, health or weapon changed during marker publication')
        for (cell, field), value in repaired.items():
            ordinal, _, label, actor = cell
            if field == marker:
                expected = ordinal >= plan['starts'][actor]
                io.require(value in ({'Bool(true)'} if expected else {'Bool(false)', '<absent/default>'}),
                           f'Render gate mismatch for pawn {actor[0]} at {label}')
            if field == fields[0] and ordinal == plan['starts'][actor]:
                io.require(value.startswith('U32(') and value not in NO_CONTROLLER,
                           f'Pawn {actor[0]} has no bound controller at publication')

        events = event_rows(Path(source['path']))
        io.require(events == event_rows(Path(receiver['path'])) == event_rows(candidate), 'Source events changed')
        decoder = toolset.tool('demo-writer')
        for name, arguments in (('verify', [candidate]),
                                ('roundtrip', [candidate, '--limit', '100000000', '--include-full-packets'])):
            result = subprocess.run([decoder, name, *arguments], capture_output=True, timeout=420)
            (out / (name + '.log')).write_bytes(result.stdout + result.stderr)
            io.require(result.returncode == 0, f'{name} failed')
        output = pin_demo(candidate)
        light_path = out / 'light-probe-binding.json'
        check_light_probes([str(candidate), '--sha256', output['sha256'], '--out', str(light_path)])
        playback = checked_playback(output, *playback_evidence) if playback_evidence else None
        toolset.check_unchanged()
        io.require(all(pin_demo(ref['path']) == ref for ref in (source, receiver, reference, output)) and
                   all(io.pin(ref['path']) == ref for ref in tools.values()), 'A render-gate input or output changed')
        receipt = dump(out / 'upgrade-receipt.json', dict(schema='movement-render-gate-upgrade.v1', producer=io.pin(__file__),
            source=source, input=receiver, reference=reference, tools=tools, output=output, marker_path=marker, append=append,
            original_command_witnesses=list(plan['witnesses'].values()), steps=steps, events_preserved=len(events),
            native_playback=playback, native_playback_qualified=playback is not None, native_pose_qualified=False,
            light_probe_binding=io.pin(light_path), verified_preserved_fields=len(baseline),
            verified_marker_fields=len(repaired)-len(baseline), conversion_qualified=False, promoted=False))
        ready = True
        return receipt, output
    finally:
        if not ready:
            for path in (schema, created, candidate):
                if path.is_file():
                    retire(path, out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path, help='Original 14055/10231 Nuke demo')
    parser.add_argument('--receiver', type=Path, required=True, help='Converted demo with the original pawn lifetimes')
    parser.add_argument('--target-reference', type=Path, required=True, help='Current-format demo carrying the render gate schema')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--native-playback-evidence', nargs=2, type=Path, metavar=('RESULT', 'SEEK_PLAN'))
    args = parser.parse_args(argv)
    try:
        receipt, output = build(args.demo, args.receiver, args.target_reference, args.out, args.native_playback_evidence)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Movement render gate failed: {error}\n')
    print(json.dumps(dict(receipt=receipt, output=output)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
