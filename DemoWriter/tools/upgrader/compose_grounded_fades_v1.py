"""Compose disjoint audited phase and blend windows from a common match."""

import argparse
from collections import Counter
import json
import mmap
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.validate_native_playback_2000947_v1 import exact_seeks_passed, passed
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, wire
from .numeric_report_io_v1 import document


def component(paths):
    build_ref, build = document(paths[0])
    window = build['first'], build['restored_publication']
    checks = build['checks']
    io.require(build['schema'] == 'grounded-bank-phase-carry-window.v1' and
               0 < window[0] < window[1] and build['fade_release']['release'] == window[1] and
               checks['all_target_bytes_slots_topologies_resident_verified'] and
               checks['untouched_frames_byte_exact'] and checks['non_entity_messages_equal'],
               'Audited grounded carry through an authored release required')
    candidate = pin_demo(build['candidate']['path'])
    io.require(candidate == build['candidate'], 'Retained component demo changed')
    full_ref, full = document(paths[1])
    exact_ref, exact = document(paths[2])
    io.require(all(run['source_sha256'] == candidate['sha256'] and run['source'] == candidate['path'] and
                   'ClientVersion=2000948' in run['steam_inf'].splitlines() and run['frames_saved'] == 0
                   for run in (full, exact)), 'Same installed-build component playback receipts required')
    full_ticks = [s['target'] for s in full['seeks']]
    exact_ticks = [s['target'] for s in exact['seeks']]
    io.require(full_ticks and passed(full, full_ticks) and exact_seeks_passed(exact, exact_ticks) and
               all(any(abs(t - point) <= 2 for t in exact_ticks) for point in window),
               'Component must have passed full playback and exact seeks at both boundaries')
    schedule_ref, schedule = document(build['schedule']['path'])
    io.require(schedule_ref == build['schedule'] and set(schedule) == {'writes'} and schedule['writes'],
               'Exact component schedule required')
    writes = schedule['writes']
    keys = []
    for row in writes:
        tick, field = row['tick'], row['field_path']
        io.require(window[0] <= tick <= window[1] and
                   (row['entity_index'], row['serial']) == (build['pawn'], build['serial']) and
                   len(field) == 3 and field[:2] == [9, 33] and 0 <= field[2] <= 255 and
                   row['value']['type'] == 'u32' and 0 <= row['value']['value'] <= 255,
                   'Schedule write escapes its typed recipe window')
        keys.append((tick, field[2]))
    io.require(keys == sorted(set(keys)), 'Schedule fields must be unique and ordered')
    return dict(build=build_ref, full=full_ref, exact=exact_ref, source=build['original'],
                parent=build['parent'], candidate=candidate, writer=build['writer'], window=window,
                pawn=build['pawn'], serial=build['serial'], writes=writes, schedule=schedule_ref,
                changed_frames=checks['changed_packet_kinds'], event_count=checks['events_preserved'])


def merge(parts):
    first, *rest = parts
    io.require(all(part[key] == first[key] for part in rest
                   for key in ('source', 'parent', 'writer', 'event_count')),
               'Every component needs the same source, parent and indexed writer')
    ordered = sorted(parts, key=lambda part: part['window'])
    io.require(all(a['window'][1] < b['window'][0] for a, b in zip(ordered, ordered[1:])),
               'Component packet windows overlap, including restoration')
    return ordered


def expected_frames(parts):
    expected = {}
    for part in parts:
        first, stop = part['window']
        with Path(part['candidate']['path']).open('rb') as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            frames = [(tick, raw) for _, cmd, tick, _, raw in wire.frames(data)
                      if cmd & ~64 == 7 and first <= tick <= stop]
        io.require([tick for tick, _ in frames] == list(range(first, stop + 1)),
                   'Exact dense ordinary frames required in each component')
        expected.update((tick, (part['pawn'], raw)) for tick, raw in frames)
    return expected


def verify_composition(parent, output, expected):
    """Check the full candidate against the parent and every component's exact packet bytes."""
    changed = Counter()
    count = 0
    remaining = expected.copy()
    with Path(parent).open('rb') as base, Path(output).open('rb') as edited, \
            mmap.mmap(base.fileno(), 0, access=mmap.ACCESS_READ) as left, \
            mmap.mmap(edited.fileno(), 0, access=mmap.ACCESS_READ) as right:
        for a, b in zip(wire.frames(left), wire.frames(right), strict=True):
            kind, tick = a[1] & ~64, a[2]
            io.require((kind, tick) == (b[1] & ~64, b[2]), f'Frame layout changed at {tick}')
            part = remaining.pop(tick, None) if kind == 7 else None
            if part is None:
                io.require(a[4] == b[4], f'Packet outside all components changed at {tick}')
            else:
                pawn, raw = part
                io.require(raw == b[4], f'Composed packet differs from pawn {pawn} at {tick}')
                if a[4] != b[4]:
                    changed[pawn] += 1
            count += 1
    io.require(not remaining, 'Some component packets are missing from the output')
    return dict(frame_count=count, component_packets=len(expected), changed_frames_by_pawn=dict(changed),
                component_frames_byte_exact=True, parent_frames_outside_components_byte_exact=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--component', type=Path, nargs=3, action='append', required=True,
                        metavar=('BUILD', 'FULL', 'EXACT'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--audit-existing', action='store_true', help='Verify an existing output against the same schedule')
    args = parser.parse_args()
    if args.audit_existing:
        io.ordinary_path(args.out, (io.SCRATCH,))
        io.require(not (args.out / 'result.json').exists(), 'Existing composition is already sealed')
    else:
        fresh_directory(args.out)
    io.require(2 <= len(args.component) <= 8, 'Two to eight audited components required')
    parts = merge([component(paths) for paths in args.component])
    head = parts[0]
    parent, source, writer = (head[name] for name in ('parent', 'source', 'writer'))
    io.require(pin_demo(parent['path']) == parent and pin_demo(source['path']) == source and
               io.pin(writer['path']) == writer, 'Exact immutable composition inputs required')
    expected = expected_frames(parts)
    tools = Toolset()
    schedule, candidate = args.out / 'schedule.json', args.out / 'candidate.dem'
    scheduled = dict(writes=[row for part in parts for row in part['writes']])
    argv = [writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
            parent['path'], str(schedule), str(candidate)]
    if args.audit_existing:
        io.require(document(schedule)[1] == scheduled, 'Existing composition schedule differs')
    else:
        args.out.mkdir()
        with schedule.open('x', encoding='utf8') as stream:
            json.dump(scheduled, stream, indent=2)
            stream.write('\n')
        run = subprocess.run(argv, capture_output=True, timeout=360)
        (args.out / 'writer.log').write_bytes(run.stdout + run.stderr)
        run.check_returncode()
    output_ref = pin_demo(candidate)
    checks = verify_composition(parent['path'], candidate, expected)
    change_counts = Counter()
    for part in parts:
        change_counts[part['pawn']] += part['changed_frames']['7']
    io.require(checks['changed_frames_by_pawn'] == change_counts, 'Changed packet coverage differs from component audits')
    events = event_rows(Path(parent['path']))
    io.require(len(events) == head['event_count'] and event_rows(candidate) == events, 'Match event stream changed')
    checks['events_preserved'] = len(events)
    for cmd, options in (('verify', []), ('roundtrip', ['--limit', '100000000', '--include-full-packets'])):
        execution = subprocess.run([str(tools.tool('demo-writer')), cmd, *options, str(candidate)],
                                   capture_output=True, timeout=360)
        (args.out / (cmd + '.log')).write_bytes(execution.stdout + execution.stderr)
        execution.check_returncode()
    tools.check_unchanged()
    metadata = [{k: v for k, v in part.items() if k not in ('writes', 'parent', 'writer', 'source')} for part in parts]
    io.require(all(pin_demo(ref['path']) == ref for ref in (parent, source, output_ref, *(p['candidate'] for p in parts)))
               and all(io.pin(part[key]['path']) == part[key] for part in parts
                       for key in ('schedule', 'build', 'full', 'exact')) and io.pin(writer['path']) == writer,
               'Composition input changed during verification')
    result = dict(schema='composed-grounded-fades.v1', producer=io.pin(__file__), parent=parent,
                  original=source, writer=writer, candidate=output_ref, checks=checks,
                  schedule=io.pin(schedule), components=metadata, compiler_argv=argv,
                  audited_existing=args.audit_existing, promoted=False)
    path = args.out / 'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)


if __name__ == '__main__':
    main()
