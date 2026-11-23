"""Apply a bounded, ordinary-packet body trial and verify the exact result."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .apply_bounded_timing_timeline_v1 import check_envelope
from .build_phase_carry_window_v1 import changed_frames, complementary_fields
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import event_rows
from .extract_original_body_inputs_v1 import source_value
from .numeric_report_io_v1 import document
from .stream_entity_audit_v1 import run


def body_field_paths(frame):
    size = len(bytes.fromhex(frame['payload']))
    return [[9, 35], [9, 34], [9, 33], *[[9, 32, slot, 0] for slot in range(16)],
            *[[9, 33, index] for index in range(size + 1)]]


def verify_resident_body(tools, candidate, directory, pawn, serial, frames, versions):
    queries = [dict(tick=row['label'], entity_id=pawn, class_id=38, serial=serial,
                    field_paths=body_field_paths(row)) for row in frames]
    cells = defaultdict(dict)
    with TemporaryDirectory(dir=directory, prefix='typed-body-') as temp:
        scratch = Path(temp)
        query = scratch / 'query.json'
        query.write_text(json.dumps(dict(queries=queries)), encoding='utf8')
        command = [str(tools.tool('audit-entity-fields')), str(candidate), str(query)]
        for row in run(command, scratch / 'reader.log', timeout=185):
            key = tuple(row['field_path'])
            io.require((row['entity_id'], row['class_id'], row['serial']) == (pawn, 38, serial)
                       and key not in cells[row['tick']], 'Unexpected or duplicate body field')
            cells[row['tick']][key] = row['value']
    io.require(set(cells) == {row['label'] for row in frames}, 'Body readback labels differ')
    for row in frames:
        label = row['label']
        fields = cells[label]
        payload = bytes.fromhex(row['payload'])
        io.require(set(fields) == {tuple(path) for path in body_field_paths(row)}, 'Body field set differs')
        io.require([source_value(fields[k]) for k in ((9, 35), (9, 34), (9, 33))] ==
                   [versions[label], row['active_slot'], len(payload)], 'Version, slot or payload width differs')
        io.require(fields[9, 33, len(payload)] == '<absent/default>'
                   and bytes(source_value(fields[9, 33, i]) for i in range(len(payload))) == payload,
                   'Resident body bytes differ')
        pool = [bytes(json.loads(fields[9, 32, i, 0][7:-1])).hex().upper() for i in range(16)]
        io.require(pool == row['topology_pool'], 'Complete topology pool differs')
    return sum(len(fields) for fields in cells.values())


def write_trial(directory, parent, writer, schedule_ref, *, readback_frames, versions):
    """Write the modified interval plus restore, with one unedited anchor for readback."""
    io.require(pin_demo(parent['path']) == parent and io.pin(writer['path']) == writer,
               'Exact parent and body writer required')
    schedule_actual, schedule = document(schedule_ref['path'])
    io.require(schedule_actual == schedule_ref and schedule['base_demo_sha256'] == parent['sha256']
               and readback_frames[1:] == schedule['frames'], 'Exact body schedule required')
    labels = [row['label'] for row in readback_frames]
    io.require(3 <= len(labels) <= 129 and labels == list(range(labels[0], labels[-1] + 1))
               and set(labels) == set(versions), 'Contiguous anchor, live interval and restore required')
    candidate = directory / 'candidate.dem'
    io.require(not candidate.exists(), 'Trial demo already exists')
    verify = subprocess.run([writer['path'], parent['path'], schedule_ref['path'], str(candidate)],
                            capture_output=True, timeout=180)
    (directory / 'writer.log').write_bytes(verify.stdout + verify.stderr)
    verify.check_returncode()
    io.require(verify.stdout.decode().startswith(f"applied {len(schedule['frames'])} compiled body recipes"),
               'Writer publication count differs')

    first, stop = labels[1], labels[-1]
    count, frames = check_envelope(parent['path'], candidate, first)
    expected = [(7, tick) for tick in range(first, stop)]
    changes = changed_frames(parent['path'], candidate)
    io.require(changes in (expected, [*expected, (7, stop)]) and count == len(changes),
               'Only the bounded ordinary frame range may change')
    tools = Toolset()
    pawn, serial = schedule['pawn'], schedule['serial']
    typed = verify_resident_body(tools, candidate, directory, pawn, serial, readback_frames, versions)
    oracle = tools.tool('demo-writer')
    fields = dict(pawn=pawn, first=first, last=stop, include_pool=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        base = pool.submit(complementary_fields, oracle, parent['path'], **fields)
        complementary = complementary_fields(oracle, candidate, **fields)
        io.require(base.result() == complementary, 'Complementary physical writes differ')
    events = event_rows(candidate)
    io.require(events == event_rows(Path(parent['path'])), 'Game events differ')
    for name, args in (('verify', []), ('roundtrip', ['--limit', '100000000', '--include-full-packets'])):
        result = subprocess.run([str(oracle), name, *args, str(candidate)], capture_output=True, timeout=220)
        (directory / (name + '.log')).write_bytes(result.stdout + result.stderr)
        result.check_returncode()
    tools.check_unchanged()
    return dict(output=pin_demo(candidate), first=first, restore=stop, changed_frames=len(changes),
                frame_count=frames, exact_fields=typed, unchanged_fields=complementary,
                events_preserved=len(events))
