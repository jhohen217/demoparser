"""Reapply verified body phase repairs to a new timing pass for the same source."""

import argparse
from collections import defaultdict
from contextlib import ExitStack
import mmap
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .audit_body_aim_wire_bits_v1 import digest_lines
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, one_field, payload, wire
from .numeric_report_io_v1 import document
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups


def packet_complement(frame):
    packet = payload(frame)
    stream = one_field(packet, 3)
    messages = []
    for kind, body, _, _ in wire.messages(stream):
        # The indexed writer regenerates entity data and the per-entry bit lengths.
        if kind == 55:
            fields = list(wire.fields(body))
            counts = []
            for tag, _, sizes, _ in fields:
                if tag != 13:
                    continue
                offset = count = 0
                while offset < len(sizes):
                    _, offset = wire.varint(sizes, offset)
                    count += 1
                counts.append(count)
            body = tuple(raw for tag, _, _, raw in fields if tag not in (7, 13)), counts
        messages.append((kind, body))
    return tuple(raw for tag, _, _, raw in wire.fields(packet) if tag != 3), messages


def verify_frames(previous, repaired, timed, targets, output=None, *, overlaps=None):
    """Verify packet identity and defer shared ordinary packets to typed auditing."""
    seen = set()
    with ExitStack() as resources:
        def frames(path):
            f = resources.enter_context(Path(path).open('rb'))
            data = resources.enter_context(mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ))
            return wire.frames(data)

        paths = [previous, repaired, timed]
        if output is not None:
            paths.append(output)
        count = 0
        for packets in zip(*(frames(path) for path in paths), strict=True):
            count += 1
            before, body, timing, *result = packets
            frame = before[1] & ~64, before[2]
            io.require(all((p[1] & ~64, p[2]) == frame for p in packets),
                       f'Demo packet envelope differs at {frame}')
            body_changed = before[4] != body[4]
            shared = body_changed and before[4] != timing[4]
            if body_changed:
                io.require(frame in targets and frame not in seen,
                           f'Body phase and weapon timing edits overlap or escape the reviewed packet set at {frame}')
                seen.add(frame)
            if shared:
                io.require(overlaps is not None and frame[0] == 7, f'Unverified body and timing overlap at {frame}')
                if not result:
                    overlaps.add(frame)
                else:
                    io.require(frame in overlaps and result[0][4] != timing[4]
                               and packet_complement(result[0]) == packet_complement(timing),
                               f'Combined shared packet has unexpected framing or messages at {frame}')
            expected = body[4] if body_changed else timing[4]
            if result and not shared:
                io.require(result[0][4] == expected, f'Combined packet differs from its verified input at {frame}')
    io.require(seen == targets, 'Some verified body phase packets were absent')
    return count


def verify_shared_fields(out, overlaps, writes, tools, demos):
    """Check the complete body state and complementary delta bits where edits share a packet."""
    ticks = {t for _, t in overlaps}
    subjects = defaultdict(set)
    for row in writes:
        if row['tick'] in ticks:
            subjects[row['tick']].add((row['entity_index'], row['class_id'], row['serial']))
    io.require(subjects.keys() == ticks, 'Shared packets require exact scheduled body generations')
    paths = [[9, 35], [9, 34], [9, 33]] + [[9, 32, i, 0] for i in range(16)] + [[9, 33, i] for i in range(96)]
    query = out/'shared-queries.jsonl'
    with query.open('x', encoding='utf8') as stream:
        write_query_groups(stream, (dict(tick=tick, entity_id=entity, class_id=cls,
            serial=serial, field_paths=paths) for tick, group in sorted(subjects.items())
            for entity, cls, serial in sorted(group)))
    expected = {(t, *subject, tuple(path)) for t, group in subjects.items() for subject in group for path in paths}

    def resident(role):
        command = [tools['resident_auditor']['path'], demos[role], str(query)]
        values = {}
        for row in run(command, out/(role+'-shared.log'), timeout=180, decode=read_json_lines):
            key = (row['tick'], row['entity_id'], row['class_id'], row['serial'], tuple(row['field_path']))
            io.require(key not in values or values[key] == row['value'], 'Conflicting shared resident field')
            values[key] = row['value']
        io.require(values.keys() == expected, 'Incomplete shared resident body audit')
        return values

    before = resident('previous')
    io.require(before == resident('timed') and resident('repaired') == resident('combined'),
               'Shared timing edits disagree with the reviewed body phase input or result')
    for t, group in subjects.items():
        for subject in group:
            width = before[t, *subject, (9, 33)]
            io.require(before[t, *subject, (9, 35)] == 'I32(2)' and width.startswith('U32(')
                       and 0 < int(width[4:-1]) <= 96, 'Shared body vector is outside the reviewed layout')
    complement = []
    for tick, group in sorted(subjects.items()):
        def digest(path):
            argv = [tools['schema_reader']['path'], 'fields', '--entity=-1', '--from', str(tick),
                    '--to', str(tick), '--raw', path]
            data = subprocess.check_output(argv, timeout=180, encoding='utf8')
            io.require(len(data) <= 32*1024**2, 'Bounded shared packet field audit required')
            return digest_lines(data.splitlines(), targets=[(entity, tick, tick) for entity, _, _ in group])

        before = digest(demos['timed'])
        io.require(before == digest(demos['combined']), 'Non-body field writes differ in a shared packet')
        complement.append(dict(tick=tick, **before))
    retire(query, out)
    return dict(complete_body_fields=len(expected), complementary_fields=complement)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference', 'timing', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    proof_ref, proof = document(args.reference)
    timing_ref, timing = document(args.timing)
    check_ref, check = document(proof['receiver_check']['path'])
    previous_ref, previous = document(check['timing']['path'])
    schedule_ref, schedule = document(proof['schedule']['path'])
    source = timing['source']
    timed, old, repaired = timing['output'], proof['timed'], proof['candidate']
    writer = timing['writer']
    audit_tools = {name: timing[name] for name in ('resident_auditor', 'schema_reader')}
    io.require(proof['schema'] == 'scoped-body-weapontiming-composition.2000948.v1'
               and check_ref == proof['receiver_check'] and check['body_receiver_equal']
               and check['roles']['receiver'] == old and previous_ref == check['timing']
               and previous['output'] == old and previous['base_receipt'] == timing['external_base_receipt']
               and proof['original'] == check['source'] == previous['source'] == source
               and proof['body_readback_matches_measured_repairs'] and timing['original_events_unchanged']
               and previous['preserved_events'] == proof['events_preserved'] == timing['original_event_count']
               and schedule_ref == check['schedule'] == proof['schedule']
               and check['expected_writes'] == len(schedule['writes'])
               and proof['writer'] == writer == io.pin(writer['path'])
               and all(io.pin(ref['path']) == ref for ref in audit_tools.values())
               and all(pin_demo(d['path']) == d for d in (source, timed, old, repaired)),
               'Verified body phase repairs and weapon timing on the same source and conversion base are required')
    targets = {(kind, tick) for kind, key in ((7, 'ordinary_tick_changes'), (13, 'checkpoint_changes'))
               for tick in proof[key]}
    io.require(targets, 'Verified body phase packet edits required')
    overlaps = set()
    count = verify_frames(old['path'], repaired['path'], timed['path'], targets, overlaps=overlaps)
    io.require(count == proof['total_frames'], 'Reference frame count differs from the proof')
    args.out.mkdir()
    output = args.out/'candidate.dem'
    command = [writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
               timed['path'], schedule_ref['path'], str(output)]
    wrote = subprocess.run(command, capture_output=True, timeout=360)
    log = args.out/'writer.log'
    log.write_bytes(wrote.stdout + wrote.stderr)
    wrote.check_returncode()
    verify_frames(old['path'], repaired['path'], timed['path'], targets, output, overlaps=overlaps)
    shared_proof = verify_shared_fields(args.out, overlaps, schedule['writes'], audit_tools, dict(
        previous=old['path'], repaired=repaired['path'], timed=timed['path'], combined=str(output))) if overlaps else None
    events = event_rows(Path(source['path']))
    io.require(len(events) == proof['events_preserved'] and event_rows(output) == events
               and all(io.pin(ref['path']) == ref for ref in (proof_ref, timing_ref, schedule_ref, writer))
               and all(pin_demo(d['path']) == d for d in (source, timed, old, repaired)),
               'Original events or composition inputs changed')
    print(dump(args.out/'receipt.json', dict(schema='verified-body-phase-reapplication.v1',
        producer=io.pin(__file__), source=source, timing=timing_ref, reference=proof_ref,
        schedule=schedule_ref, output=pin_demo(output), writer_log=io.pin(log),
        changed_frames=sorted(targets), exact_verified_body_packets=len(targets-overlaps),
        shared_packets=sorted(overlaps), shared_field_proof=shared_proof,
        frame_count=count, events_preserved=len(events), native_qualified=False, promoted=False)))
    return 0
