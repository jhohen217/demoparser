"""Restore the recoil timestamp on full legacy Nuke matches, including seeks."""

import argparse
from collections import Counter, defaultdict
import json
import mmap
from pathlib import Path
import re
import subprocess

import cramjam

from .apply_bounded_timing_timeline_v1 import check_envelope, retire
from .audit_external_player_state_v1 import class_id
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import demo_header, event_rows, legacy_build, one_field, payload, recorded_map, wire
from .source_recoil_tick_repair_v1 import OLD_NAME, NEW_NAME, field_chain, field_rows, lifetime, source_values


def packet_layout(path, clock_labels):
    """Index entity packets at explicit source publications and every checkpoint."""
    frames = {}
    with path.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for ordinal, frame in enumerate(wire.frames(data)):
            kind, label = frame[1] & ~64, frame[2]
            if kind not in (7, 13) or (kind != 13 and label not in clock_labels):
                continue
            packet = one_field(payload(frame), 2) if kind == 13 else payload(frame)
            messages = list(wire.messages(one_field(packet, 3)))
            if not any(row[0] == 55 for row in messages):
                continue
            ticks = [v for ty, body, *_ in messages if ty == 4
                     for n, wt, v, _ in wire.fields(body) if n == 1 and wt == 0]
            io.require(len(ticks) == 1, f'One NET tick required for entity packet {ordinal}')
            frames[ordinal] = (kind, label, ticks[0])
    return frames


def snapshot_values(rows, queries, frames, name, typename):
    """Keep ordinary and checkpoint copies distinct at the same label."""
    by_query = {(row['tick'], row['entity_id']): row for row in queries}
    by_label = defaultdict(set)
    for ordinal, (_, label, _) in frames.items():
        by_label[label].add(ordinal)
    result = defaultdict(dict)
    for row in rows:
        cell = row['tick'], row['entity_id']
        query = by_query.get(cell)
        ordinal = row['source_frame_ordinal']
        kind = row['source_frame_command']
        io.require(query is not None and ordinal in frames and frames[ordinal][:2] == (kind, cell[0])
                   and (row['class_id'], row['serial']) == (query['class_id'], query['serial'])
                   and [row['field_path']] == query['field_paths']
                   and row['field_name'] == name and row['schema_type'] == typename
                   and ordinal not in result[cell], 'Unexpected physical recoil timestamp observation')
        raw = row['value']
        value = re.fullmatch(r'I32\((-?\d+)\)', raw)
        io.require(raw == '<absent/default>' or value is not None, 'Typed signed timestamp required')
        result[cell][ordinal] = None if value is None else int(value[1])
    io.require(result.keys() == by_query.keys(), 'Incomplete recoil timestamp readback')
    for cell, copies in result.items():
        io.require(copies.keys() == by_label[cell[0]], f'Physical frame coverage differs at {cell}')
    return result


def collect_schedule(raw_writes, observations, checkpoint_labels):
    """Seed each recorded checkpoint value, including held source timestamps."""
    writes = {}
    for cell, copies in sorted(observations.items()):
        values = set(copies.values())
        io.require(len(values) == 1, f'Ordinary and checkpoint timestamp disagree at {cell}')
        value = next(iter(values))
        if cell in raw_writes:
            io.require(raw_writes[cell] == value, f'Physical timestamp disagrees with the publication at {cell}')
        if value is not None and (cell in raw_writes or cell[0] in checkpoint_labels):
            writes[cell] = value
    io.require(raw_writes.keys() <= writes.keys(), 'A source recoil publication has no schedule entry')
    return writes


def match_raw_writes(rows, writes, path):
    """Verify published values and wire bits independently of resident state."""
    counts = Counter()
    for row in rows:
        if row['name'] == NEW_NAME + 'InterpAmount':
            continue  # The field CLI matches substrings.
        cell = row['tick'], row['entity']
        io.require(row['name'] == NEW_NAME and row['path'] == path and cell in writes,
                   f'Unexpected target recoil timestamp publication at {cell}')
        value = writes[cell]
        bits, raw = row['bits'].split(':')
        encoded = wire.encvar((value << 1) ^ (value >> 31))
        io.require(row['value'] == f'I32({value})' and int(bits) == 8 * len(encoded)
                   and bytes.fromhex(raw) == encoded, f'Target recoil timestamp bits differ at {cell}')
        counts[cell] += 1
    return counts


def schema(path, names):
    with path.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        serializers, _ = schema_from_demo(data, cramjam.snappy.decompress_raw)
        leaf = field_chain(serializers, ('CCSPlayerPawn', *names))
        return demo_header(data), class_id(data, 'CCSPlayerPawn'), leaf


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('original', 'candidate', 'packet-reader', 'writer', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--packet-reader-sha256', required=True)
    parser.add_argument('--writer-sha256', required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source, parent = pin_demo(args.original), pin_demo(args.candidate)
    reader, writer = io.pin(args.packet_reader), io.pin(args.writer)
    io.require(reader['sha256'] == args.packet_reader_sha256.upper()
               and writer['sha256'] == args.writer_sha256.upper(), 'Exact timestamp reader and writer required')
    tools = Toolset()
    demo_writer = tools.tool('demo-writer')
    args.out.mkdir()

    def command(args_list, name, limit=24 * 1024**2):
        proc = subprocess.run(list(map(str, args_list)), capture_output=True, timeout=360)
        (args.out / f'{name}.stderr.log').write_bytes(proc.stderr)
        io.require(proc.returncode == 0, f'{name} failed with exit code {proc.returncode}')
        io.require(len(proc.stdout) <= limit, f'{name} response exceeded its bound')
        return proc.stdout

    old_header, old_class, old_leaf = schema(args.original, ('m_aimPunchTickBase',))
    new_header, new_class, new_leaf = schema(args.candidate, ('m_pAimPunchServices', 'm_predictableBaseTick'))
    origin = old_header[15]
    io.require(legacy_build(old_header) and new_header[2] > old_header[2]
               and recorded_map(old_header) == recorded_map(new_header) == 'de_nuke'
               and new_header[15] == origin and old_leaf['leaf']['var_type'] == 'int32'
               and new_leaf['leaf']['var_type'] == 'GameTick_t', 'Full 14055 Nuke source and aligned converted schema required')
    with args.original.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        last = max(f[2] for f in wire.frames(data) if f[1] & ~64 in (7, 13))

    def raw_fields(path, name, role):
        raw = command([demo_writer, 'fields', path, '--entity=-1', '--from=0', f'--to={last}',
                       '--only', name.rsplit('.', 1)[-1], '--raw'], f'{role}-timestamp-fields')
        return list(field_rows(raw.decode('utf8').splitlines()))

    raw, duplicates = source_values(raw_fields(args.original, OLD_NAME, 'source'), old_leaf['path'])
    io.require(all(r['name'] == NEW_NAME + 'InterpAmount' for r in raw_fields(args.candidate, NEW_NAME, 'parent')),
               'Expected a converted input with the entire timestamp timeline absent')
    focus = {tick for tick, _ in raw} | {0}
    old_frames = packet_layout(args.original, focus)
    checkpoints = {tick for kind, tick, _ in old_frames.values() if kind == 13}
    io.require(0 in checkpoints and any(tick > 0 for tick in checkpoints), 'Full match opening and seek checkpoints required')
    focus.update(checkpoints)
    old_frames = packet_layout(args.original, focus)
    parent_frames = packet_layout(args.candidate, focus)
    io.require(list(old_frames.values()) == list(parent_frames.values())
               and all(server == label + origin for _, label, server in old_frames.values()),
               'Source and converted entity packet clocks or checkpoints differ')
    print(f'{len(raw)} explicit writes across {len(focus)} source packet labels', flush=True)

    def lifetimes(path, cid, role):
        rows = json.loads(command([tools.tool('inspect-entity-events'), path], f'{role}-lifetimes'))
        result = defaultdict(list)
        for row in rows:
            if row['class_id'] == cid:
                result[row['entity']].append(row)
        return result

    source_lifetimes = lifetimes(args.original, old_class, 'source')
    target_lifetimes = lifetimes(args.candidate, new_class, 'parent')
    cells = set(raw)
    for pawn, rows in source_lifetimes.items():
        for row in rows:
            if row['checkpoint'] and row['kind'] == 'create':
                io.require(row['tick'] in checkpoints, 'Unexpected source checkpoint pawn creation')
                cells.add((row['tick'], pawn))
    identities = {}
    for tick, pawn in sorted(cells):
        serial = lifetime(source_lifetimes[pawn], pawn, tick, old_class)
        io.require(serial == lifetime(target_lifetimes[pawn], pawn, tick, new_class), f'Pawn lifetime differs at {(tick, pawn)}')
        identities[tick, pawn] = serial

    def queries(cid, field_path):
        return [dict(tick=tick, entity_id=pawn, serial=serial, class_id=cid, field_paths=[field_path])
                for (tick, pawn), serial in identities.items()]

    query_path = args.out / 'timestamp-query.json'

    def observe(path, request, frames, field, kind, role):
        query_path.write_text(json.dumps(dict(queries=request)), encoding='utf8')
        rows = json.loads(command([reader['path'], path, query_path], f'{role}-packet-readback'))
        return snapshot_values(rows, request, frames, field, kind)

    old_values = observe(args.original, queries(old_class, old_leaf['path']), old_frames, OLD_NAME, 'int32', 'source')
    schedule = collect_schedule(raw, old_values, checkpoints)
    target_queries = queries(new_class, new_leaf['path'])
    initial_values = observe(args.candidate, target_queries, parent_frames, NEW_NAME, 'GameTick_t', 'parent')
    io.require(all(set(copies.values()) == {None} for copies in initial_values.values()), 'Expected absent parent values')
    schedule_path = args.out / 'schedule.json'
    writes = [dict(tick=tick, entity_index=pawn, class_id=new_class, serial=identities[tick, pawn],
                   field_path=new_leaf['path'], value=dict(type='i32', value=value))
              for (tick, pawn), value in schedule.items()]
    schedule_path.write_text(json.dumps(dict(writes=writes), separators=(',', ':')), encoding='utf8')
    output = args.out / 'candidate.dem'
    print(f'{len(writes)} writes include {len(schedule.keys() - raw.keys())} checkpoint carry values', flush=True)
    reply = command([writer['path'], '--allow-create-writes', args.candidate, schedule_path, output], 'writer').decode()
    (args.out / 'writer.log').write_text(reply, encoding='utf8')
    io.require(re.fullmatch(fr'applied {len(writes)} scheduled entity-field writes; \d+ -> \d+ bytes\s*', reply) is not None,
               'Incomplete timestamp schedule')

    fixed_frames = packet_layout(output, focus)
    io.require(fixed_frames == parent_frames, 'Repaired physical packet layout differs')
    actual = observe(output, target_queries, fixed_frames, NEW_NAME, 'GameTick_t', 'output')
    expected_counts = Counter({cell: len(actual[cell]) for cell in schedule})
    io.require(all(set(copies.values()) == {schedule.get(cell)} for cell, copies in actual.items()),
               'A linear or checkpoint resident value diverges from the source')
    io.require(match_raw_writes(raw_fields(output, NEW_NAME, 'output'), schedule, new_leaf['path']) == expected_counts,
               'Unexpected physical recoil timestamp write count')
    changed_frames, verified_frames = check_envelope(args.candidate, output, min(t for t, _ in schedule))
    io.require(changed_frames == len({ordinal for cell in schedule for ordinal in actual[cell]}),
               'Unexpected packet change count')
    source_events = event_rows(args.original)
    io.require(event_rows(output) == event_rows(args.candidate) == source_events, 'Match event stream changed')
    for check, flags in (('verify', []), ('roundtrip', ['--limit', '100000000', '--include-full-packets'])):
        (args.out / f'{check}.log').write_bytes(command([demo_writer, check, output, *flags], check))
    io.require(pin_demo(args.original) == source and pin_demo(args.candidate) == parent
               and io.pin(args.packet_reader) == reader and io.pin(args.writer) == writer, 'Inputs changed during repair')
    tools.check_unchanged()
    retire(query_path, args.out)
    repaired = pin_demo(output)
    report = dict(schema='full-nuke-source-recoil-tick-repair.v2', producer=io.pin(__file__), source=source, parent=parent,
                  candidate=repaired, output=repaired, toolset=tools.receipt(), packet_reader=reader, writer=writer,
                  source_path=old_leaf['path'], target_path=new_leaf['path'], origin=origin, last=last,
                  source_unique_writes=len(raw), source_duplicate_writes=duplicates,
                  schedule=io.pin(schedule_path), scheduled_writes=len(writes),
                  added_checkpoint_carry=len(schedule.keys() - raw.keys()), checkpoints=sorted(checkpoints),
                  physical_write_readbacks=sum(expected_counts.values()),
                  physical_resident_readbacks=sum(map(len, actual.values())), opening_writes=sum(t == 0 for t, _ in schedule),
                  changed_frames=changed_frames, checked_frame_envelopes=verified_frames, events_preserved=len(source_events),
                  structural_and_fullpacket_roundtrip_passed=True, native_playback_qualified=False, promoted=False)
    result = args.out / 'result.json'
    result.write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    print(json.dumps(io.pin(result)))


if __name__ == '__main__':
    main()
