"""Rebuild a supported stock T knife to standing AK third-person handoff."""

import argparse
from contextlib import closing
import csv
import hashlib
import json
import mmap
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .apply_bounded_timing_timeline_v1 import check_envelope, retire, schedule_row
from .apply_grounded_fade_cohort_v1 import dump
from .audit_external_player_state_v1 import class_id
from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .compile_settled_draw_carry_v1 import FADE_WEIGHTS, compile_settled_draw_carry
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, legacy_build, read_header, recorded_map
from .extract_legacy_action_intents_v1 import serializer_paths
from .numeric_report_io_v1 import document
from .publish_current_body_timeline_v1 import body_paths
from .restore_movement_render_gate_v1 import reviewed_tools
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


RESOURCE_CONTEXT = 65539
PROFILE_SHA = 'FD35666B052E52468B6EB2405F1DFB3DF9ABEAF4AF75FD059A91CB9ED289E932'
KNIFE_DRAW = 'animation/anims/world/knife/default_t/draw_default_t.vnmclip_c'
AK_DRAW = 'animation/anims/world/rifle/rifle_ak/draw_ak.vnmclip_c'
ABSENT = '<absent/default>'


def resident(reader, demo, actor, queries, directory, name):
    path = directory / f'{name}-queries.jsonl'
    with path.open('x', encoding='utf8') as stream:
        write_query_groups(stream, (dict(tick=tick, entity_id=actor[0], class_id=actor[1], serial=actor[2],
                                         field_paths=fields) for tick, fields in queries.items()))
    cells = {}
    try:
        command = [reader['path'], demo['path'], str(path)]
        with closing(run(command, directory / f'{name}-reader.log', timeout=240, decode=read_json_lines)) as rows:
            for row in rows:
                key = row['tick'], tuple(row['field_path'])
                io.require(key not in cells and (row['entity_id'], row['class_id'], row['serial']) == actor,
                           'Expected one resident pawn lifetime and one value per field and tick')
                cells[key] = row['value']
    finally:
        retire(path, directory)
    io.require(cells.keys() == {(tick, field) for tick, fields in queries.items() for field in fields},
               'Incomplete resident state')
    return cells


def settled_draw(pose, edge, version, bank, context):
    frames = range(edge, edge + len(FADE_WEIGHTS) + 1)
    outgoing_handle = pose[edge - 1]['active_weapon_handle']
    incoming_handle = pose[edge]['active_weapon_handle']
    io.require(outgoing_handle != incoming_handle and all(0 < int(handle) < 0xffffff
               for handle in (outgoing_handle, incoming_handle))
               and all(pose[t]['active_weapon_handle'] == incoming_handle for t in frames),
               'Expected a held-weapon change and one incoming weapon through the fade and restore')
    # Limit the witness to the current continuous outgoing equip interval.
    start = edge - 1
    while start - 1 in pose and pose[start - 1]['active_weapon_handle'] == outgoing_handle:
        start -= 1
    io.require(start > min(pose), 'Capture must include the outgoing draw edge')
    outgoing = bank.clip_index(KNIFE_DRAW, RESOURCE_CONTEXT)
    incoming = bank.clip_index(AK_DRAW, RESOURCE_CONTEXT)
    latest = None
    for tick in range(start, edge):
        io.require(version[tick] == 'I32(2)', 'Expected version 2 during the outgoing equip')
        row = pose[tick]
        recipe = decode(bytes.fromhex(row['topology_hex']), payload_bytes(row), context)
        for field in recipe['payload']['fields']:
            if field['name'].endswith('.sample.resource_index') and field['raw'] == outgoing:
                latest = tick, field['name'].split('.')[0], recipe
    io.require(latest is not None, 'Standing stock T knife draw sample missing')
    tick, task, recipe = latest
    phase = next(field['raw'] for field in recipe['payload']['fields']
                 if field['name'] == f'{task}.sample.normalized_time_raw16')
    return outgoing, incoming, phase, dict(draw_start=start, last_sample=tick, phase=phase,
                                           outgoing_handle=int(outgoing_handle), incoming_handle=int(incoming_handle))


def complement(oracle, demo, actor, payload_path, slot_path, edge, restore):
    raw = subprocess.check_output([oracle, 'fields', '--entity=-1', '--from', str(edge), '--to', str(restore),
                                   '--raw', demo['path']], timeout=180)
    digest = hashlib.sha256()
    count = 0
    for line in raw.splitlines():
        line = line.strip()
        if not line.startswith(b'entity ') or b' path ' not in line or b' bits ' not in line:
            continue
        entity = int(line.split(None, 2)[1])
        path = tuple(json.loads(line.rsplit(b' path ', 1)[1].split(b' bits ', 1)[0]))
        if entity == actor[0] and (path == slot_path or path[:len(payload_path)] == payload_path):
            continue
        digest.update(line + b'\n')
        count += 1
    io.require(count > 0, 'Complementary physical writes must be observable')
    return dict(fields=count, sha256=digest.hexdigest().upper())


def build(source_path, receiver_receipt, pawn, serial, start, edge, directory):
    directory = fresh_directory(directory)
    producer = io.pin(__file__)
    restore = edge + len(FADE_WEIGHTS)
    io.require(0 <= start < edge - 1 and edge - start <= 256, 'Bounded previous-equip interval required')
    upstream, receipt = document(receiver_receipt)
    source = pin_demo(source_path)
    receiver = pin_demo(receipt['output']['path'])
    source_header, receiver_header = (read_header(ref['path']) for ref in (source, receiver))
    io.require(receipt['schema'] == 'movement-render-gate-upgrade.v1'
               and source == receipt['source'] and receiver == receipt['output']
               and legacy_build(source_header) and not legacy_build(receiver_header)
               and recorded_map(source_header) == recorded_map(receiver_header) == 'de_nuke',
               'Receiver must come from the movement render gate applied to this source')
    profile, resources = document(DEFAULT_PROFILE)
    io.require(profile['sha256'] == PROFILE_SHA, 'Reviewed resource map required')
    bank = ResourceIndexMap(resources)
    context = dict(bank.context(RESOURCE_CONTEXT), recipe_version=2)
    tools = reviewed_tools()
    toolset = Toolset()
    oracle = toolset.tool('demo-writer')
    held_path = tuple(serializer_paths(tools['schema']['path'], receiver['path'], 'CCSPlayerPawn',
                                       ('m_hActiveWeapon',))['m_hActiveWeapon'])
    with Path(receiver['path']).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        actor = pawn, class_id(data, 'CCSPlayerPawn'), serial
        paths = {name: tuple(value) for name, value in body_paths(data).items()}

    directory.mkdir()
    candidate = directory / 'candidate.dem'
    pose_path = directory / 'temporary-pose.csv'
    ready = False
    try:
        command = [oracle, 'pose', receiver['path'], '--entity', str(pawn), '--from', str(start),
                   '--to', str(restore), '--output', pose_path]
        subprocess.run(command, check=True, capture_output=True, timeout=240)
        with pose_path.open(newline='', encoding='utf8') as stream:
            rows = list(csv.DictReader(stream))
        io.require([int(row['tick']) for row in rows] == list(range(start, restore + 1))
                   and all(row['life_state'] == '0' for row in rows), 'Dense live pawn history required')
        pose = dict(zip(range(start, restore + 1), rows, strict=True))
        pool = [(*paths['slots'], slot, 0) for slot in range(16)]
        frames = range(edge - 1, restore + 1)
        query = {t: [held_path, paths['version']] for t in pose}
        for t in frames:
            query[t].extend((paths['active'], *pool))
        before = resident(tools['resident'], receiver, actor, query, directory, 'before')
        io.require(all(before[t, held_path] == f"U32({row['active_weapon_handle']})" for t, row in pose.items()),
                   'Pose export must agree with the resident weapon timeline')
        versions = {t: before[t, paths['version']] for t in pose}
        outgoing, incoming, phase, witness = settled_draw(pose, edge, versions, bank, context)
        slots = {t: int(pose[t]['slot']) for t in frames}
        slot = slots[edge]
        affected = range(edge, restore)
        io.require(all(0 <= slots[t] < len(pool) and versions[t] == 'I32(2)'
                       and before[t, paths['active']] == f'U32({slots[t]})'
                       and before[t, pool[slots[t]]] == f"Binary({list(bytes.fromhex(pose[t]['topology_hex']))})"
                       for t in frames) and all(slots[t] == slot for t in affected) and slots[restore] != slot,
                   'Expected one edited topology slot followed by a switch to an unedited slot')
        slot_path = pool[slot]
        restored = before[restore, slot_path]
        io.require(restored.startswith('Binary('), 'Edited slot must have an exact restoration value')
        expected = {key: value for key, value in before.items() if key[0] in frames}
        writes = []
        topology_values = set()
        for t in frames:
            row = pose[t]
            payload = payload_bytes(row)
            if t in affected:
                topology, payload = compile_settled_draw_carry(bytes.fromhex(row['topology_hex']), payload,
                                                              context, outgoing=outgoing, incoming=incoming,
                                                              phase=phase, age=t-edge)
                topology_values.add(topology)
                expected[t, slot_path] = f'Binary({list(topology)})'
                writes.append(schedule_row(t, (actor, paths['payload']), ('bytevector', list(payload))))
            expected[t, paths['payload']] = f'U32({len(payload)})'
            expected[t, (*paths['payload'], len(payload))] = ABSENT
            expected.update({(t, (*paths['payload'], i)): f'U32({value})' for i, value in enumerate(payload)})
        io.require(len(topology_values) == 1, 'Fade requires one topology for every compiled recipe')
        topology, = topology_values
        writes.extend(schedule_row(t, (actor, slot_path), ('binaryblock', values)) for t, values in
                      ((edge, list(topology)), (restore, json.loads(restored[7:-1]))))
        # Order topology before the first payload to retain the published packet layout.
        schedule = dump(directory / 'schedule.json', dict(writes=sorted(writes, key=lambda row:
                        (row['tick'], row['field_path']))))
        writer = tools['writer']
        result = subprocess.run([writer['path'], '--replace-existing-delta-writes', receiver['path'],
                                 schedule['path'], candidate], capture_output=True, timeout=240)
        log = directory / 'writer.log'
        log.write_bytes(result.stdout + result.stderr)
        io.require(result.returncode == 0 and result.stdout.startswith(f'applied {len(writes)} scheduled'.encode()),
                   f'Writer did not apply the complete recipe and restoration schedule. See {log}')
        edited_ticks = range(edge, restore + 1)
        changed_count, frame_count = check_envelope(receiver['path'], candidate, edge, ordinary_ticks=edited_ticks)
        io.require(changed_count == len(edited_ticks), 'All scheduled ordinary packets must change')
        output = pin_demo(candidate)
        query = {t: [path for label, path in expected if label == t] for t in frames}
        io.require(resident(tools['resident'], output, actor, query, directory, 'after') == expected,
                   'Candidate resident state does not match the rebuilt recipes and slot restoration')
        preserved = complement(oracle, receiver, actor, paths['payload'], slot_path, edge, restore)
        io.require(preserved == complement(oracle, output, actor, paths['payload'], slot_path, edge, restore),
                   'A complementary physical field write changed')
        events = event_rows(source_path)
        io.require(len(events) == receipt['events_preserved'] and events == event_rows(candidate),
                   'Original game events changed')
        for name, args in (('verify', []), ('roundtrip', ['--limit', '100000000', '--include-full-packets'])):
            check = subprocess.run([oracle, name, *args, candidate], capture_output=True, timeout=420)
            (directory / f'{name}.log').write_bytes(check.stdout + check.stderr)
            check.check_returncode()
        toolset.check_unchanged()
        io.require(all(io.pin(ref['path']) == ref for ref in (producer, upstream, profile, *tools.values()))
                   and all(pin_demo(ref['path']) == ref for ref in (source, receiver, output)),
                   'Input, tool or output changed during publication')
        receipt_ref = dump(directory / 'upgrade-receipt.json', dict(schema='settled-draw-carry-upgrade.v1',
                           producer=producer, source=source, input=receiver, upstream=upstream, output=output,
                           resource_map=profile, tools=tools, actor=actor, edit_from=edge, restore_at=restore,
                           witness=witness, edited_slot=slot, schedule=schedule, frame_count=frame_count,
                           changed_frames=[(7, tick) for tick in edited_ticks],
                           exact_fields=len(expected), complementary=preserved, events_preserved=len(events),
                           native_pose_qualified=False, conversion_qualified=False, promoted=False))
        ready = True
        return receipt_ref, output
    finally:
        if pose_path.is_file():
            retire(pose_path, directory)
        if not ready and candidate.is_file():
            retire(candidate, directory)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path)
    parser.add_argument('--receiver-receipt', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    for label in ('pawn', 'serial', 'start', 'edge'):
        parser.add_argument(f'--{label}', type=int, required=True)
    args = parser.parse_args(argv)
    try:
        receipt, output = build(args.demo, args.receiver_receipt, args.pawn, args.serial, args.start, args.edge, args.out)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Settled draw carry failed: {error}\n')
    print(json.dumps(dict(receipt=receipt, output=output)))
    return 0
