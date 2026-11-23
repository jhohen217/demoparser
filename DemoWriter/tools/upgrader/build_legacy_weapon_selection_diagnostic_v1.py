"""Isolate early legacy weapon prediction while retaining authoritative packet state."""

import argparse
from collections import defaultdict
import hashlib
import json
import mmap
from pathlib import Path
import struct
import subprocess

from bitarray import bitarray
import cramjam
from replace_resource_manifest_paths import _encode_network_message

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, payload, wire
from .numeric_report_io_v1 import document


SELECT, USER_COMMANDS = 9, 76
ATTACK, SUBTICK_MOVE = 1, 18
ENTITY_INDEX_MASK = 16383


def value(msg, tag, kind):
    results = [val for number, wt, val, _ in wire.fields(msg) if (number, wt) == (tag, kind)]
    io.require(len(results) <= 1, 'Duplicate user-command field')
    return results[0] if results else None


def full_command(command):
    usercmd = value(command, 1, 2)
    return usercmd, value(usercmd, 1, 2) if usercmd else None


def command_clock(command, base, label, origin):
    client, server = value(command, 5, 0), value(command, 4, 0)
    lead = (value(command, 6, 2) is None and server == origin+label and
            type(client) is int and client == value(base, 2, 0) and client < server)
    return client, server, lead


def plant_attack(base):
    if value(base, SELECT, 0) or any(tag == SUBTICK_MOVE for tag, _, _, _ in wire.fields(base)):
        return None, None
    buttons = value(base, 3, 2)
    attack = value(buttons, 1, 0) if buttons else None
    return buttons, attack


def edit_commands(message, label, origin, wanted, edited, plant_pawns=(), *, omit_plants=False):
    output = bytearray()
    for tag, kind, command, raw in wire.fields(message):
        if (tag, kind) != (1, 2):
            output.extend(raw)
            continue
        usercmd, base = full_command(command)
        pawn = value(base, 14, 0) if base else None
        selected = value(base, SELECT, 0) if pawn in wanted else None
        incoming = wanted.get(pawn)
        if pawn in plant_pawns:
            client, server, lead = command_clock(command, base, label, origin)
            buttons, attack = plant_attack(base)
            io.require(lead and attack and attack & ATTACK,
                       'Exact plant completion command with a simple attack hold required')
            if omit_plants:
                edited.append(dict(label=label, pawn_wire=pawn, incoming=incoming,
                                   client_tick=client, server_tick=server, attack_before=attack,
                                   omitted_command_sha256=hashlib.sha256(raw).hexdigest().upper()))
                continue
            new_buttons = wire.edit_field(buttons, 1, 0, lambda _: attack & ~ATTACK)
            new_base = wire.edit_field(base, 3, 2, lambda _: new_buttons)
            detail = dict(attack_before=attack, attack_after=attack & ~ATTACK)
        elif selected and selected == incoming & ENTITY_INDEX_MASK:
            client, server, lead = command_clock(command, base, label, origin)
            io.require(lead, 'Exact full legacy command with a client-side selection lead required')
            new_base = b''.join(raw for tag, kind, _, raw in wire.fields(base) if (tag, kind) != (SELECT, 0))
            detail = dict(selector=selected)
        else:
            output.extend(raw)
            continue
        new_usercmd = wire.edit_field(usercmd, 1, 2, lambda _: new_base)
        replacement = wire.edit_field(command, 1, 2, lambda _: new_usercmd)
        output.extend(wire.encvar(10) + wire.encvar(len(replacement)) + replacement)
        edited.append(dict(label=label, pawn_wire=pawn, incoming=incoming,
                           client_tick=client, server_tick=server, **detail))
    return bytes(output)


def edit_packet(packet, label, origin, wanted, edited, plant_pawns, *, omit_plants=False):
    def update(stream):
        output = bitarray(endian='little')
        source = bitarray(endian='little')
        source.frombytes(stream)
        consumed = 0
        for message_type, body, bits, _ in wire.messages(stream):
            consumed += len(bits)
            if message_type == USER_COMMANDS:
                new = edit_commands(body, label, origin, wanted, edited, plant_pawns, omit_plants=omit_plants)
                if new != body:
                    if not new:
                        continue
                    bits = _encode_network_message(message_type, new)
            output.extend(bits)
        output.extend(source[consumed:])
        return output.tobytes()

    return wire.edit_field(packet, 3, 2, update)


def build(data, origin, switches, *, omit_plants=False):
    by_label = defaultdict(dict)
    plant_pawns = defaultdict(set)
    for window in switches:
        for edge in window['edges']:
            pawn, label = window['pawn_wire'], edge['label']
            io.require(pawn not in by_label[label], 'Duplicate source weapon edge')
            by_label[label][pawn] = edge['incoming']
            if edge.get('plant'):
                plant_pawns[label].add(pawn)
    output, offsets, edited = bytearray(data[:16]), {}, []
    for frame in wire.frames(data):
        offset, command, label, _, raw = frame
        offsets[offset] = len(output)
        if command & ~64 == 7 and label in by_label:
            packet = payload(frame)
            new = edit_packet(packet, label, origin, by_label[label], edited, plant_pawns.get(label, ()),
                              omit_plants=omit_plants)
            if new != packet:
                encoded = bytes(cramjam.snappy.compress_raw(new)) if command & 64 else new
                raw = wire.encvar(command) + wire.encvar(label) + wire.encvar(len(encoded)) + encoded
        output.extend(raw)
    marked = {(row['label'], row['pawn_wire']) for row in edited}
    io.require(edited and len(marked) == len(edited), 'Unique matched legacy selections required')
    for offset in (8, 12):
        prior = struct.unpack_from('<I', data, offset)[0]
        if prior:
            struct.pack_into('<I', output, offset, offsets[prior])
    untouched = [dict(label=label, pawn_wire=pawn, incoming=incoming)
                 for label, handles in by_label.items() for pawn, incoming in handles.items()
                 if (label, pawn) not in marked]
    return bytes(output), edited, untouched


def recorded_edges(intents, events):
    equips = {(row['tick'], row['keys'].get('userid')) for row in events if row['name'] == 'item_equip'}
    plants = defaultdict(list)
    for row in events:
        if row['name'] == 'bomb_planted':
            keys = row['keys']
            userid, handle = keys.get('userid'), keys.get('userid_pawn')
            if type(userid) is int and type(handle) is int and (row['tick'], userid) in equips:
                plants[row['tick'], handle & ENTITY_INDEX_MASK].append(userid)
    by_pawn = defaultdict(list)
    for hold in intents['hold_intervals']:
        by_pawn[hold['pawn_wire']].append(hold)
    edges = defaultdict(dict)
    checkpoints = set(intents['checkpoints'])
    for pawn, holds in by_pawn.items():
        holds.sort(key=lambda hold: hold['start'])
        for old, new in zip(holds, holds[1:]):
            label = new['start']
            if (new['begin_kind'] != 'active_change' or old['end']+1 != label or label in checkpoints
                    or old['handle'] == new['handle'] or not old['weapon_generation']
                    or not new['weapon_generation']):
                continue
            for hold in (old, new):
                generation = hold['weapon_generation']
                io.require((generation['serial'] << 14 | generation['entity']) == hold['handle'],
                           'Exact source weapon generation required')
            io.require(pawn not in edges[label], 'Duplicate recorded transition')
            edges[label][pawn] = dict(label=label, pawn_wire=pawn, incoming=new['handle'],
                plant=old['weapon_generation']['class_name'] == 'CC4' and
                len(plants[label, pawn & ENTITY_INDEX_MASK]) == 1)
    return edges


def command_witnesses(ref, edges):
    rows = defaultdict(list)
    io.require(pin_demo(ref['path']) == ref, 'Command witness demo changed')
    with Path(ref['path']).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for frame in wire.frames(data):
            _, command, label, _, _ = frame
            if command & ~64 != 7 or label not in edges:
                continue
            packet = value(payload(frame), 3, 2)
            for kind, body, _, _ in wire.messages(packet):
                if kind != USER_COMMANDS:
                    continue
                for tag, field_type, cmd, _ in wire.fields(body):
                    if (tag, field_type) != (1, 2):
                        continue
                    _, base = full_command(cmd)
                    pawn = value(base, 14, 0) if base else None
                    if pawn in edges[label]:
                        rows[label, pawn].append(cmd)
    io.require(pin_demo(ref['path']) == ref, 'Command witness demo changed during read')
    return rows


def matched_edges(origin, edges, witnesses):
    switches = defaultdict(list)
    pending = []
    for label, actors in edges.items():
        for pawn, edge in actors.items():
            commands = witnesses.get((label, pawn), [])
            if len(commands) == 1:
                [command] = commands
                _, base = full_command(command)
                client, server, lead = command_clock(command, base, label, origin)
                selected = value(base, SELECT, 0)
                if lead and edge['plant'] and 0 < server-client <= 16:
                    _, attack = plant_attack(base)
                    if attack and attack & ATTACK:
                        switches[pawn].append(edge)
                        continue
                if lead and not edge['plant'] and selected and selected == edge['incoming'] & ENTITY_INDEX_MASK:
                    switches[pawn].append(edge)
                    continue
            pending.append(edge)
    return [dict(pawn_wire=pawn, edges=edges) for pawn, edges in switches.items()], pending


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--all-source-edges', action='store_true',
                   help='Screen all recorded selections and plant completions in the original demo')
    p.add_argument('--omit-plant-completion-command', action='store_true',
                   help='Diagnostic only: omit matched completion commands to isolate C4 grip drift')
    a = p.parse_args(argv)
    if a.omit_plant_completion_command and not a.all_source_edges:
        p.error('--omit-plant-completion-command requires --all-source-edges')
    fresh_directory(a.out)
    plan_ref, plan = document(a.plan)
    intent_ref, intents = document(plan['source_intents']['path'])
    receiver = plan['candidate']
    source = plan['source']
    io.require(intent_ref == plan['source_intents'] and intents['source'] == source and
               pin_demo(source['path']) == source and pin_demo(receiver['path']) == receiver,
               'Exact source and candidate transition inputs required')
    original_events = event_rows(Path(source['path']))
    pending = []
    if a.all_source_edges:
        io.require(intents['source_unchanged'] and not intents['candidate'] and
                   not intents['unresolved_hold_generations'], 'Fully resolved source-only hold timeline required')
        edges = recorded_edges(intents, original_events)
        witnesses = command_witnesses(source, edges)
        switches, pending = matched_edges(intents['origin'], edges, witnesses)
        selected = {(edge['label'], row['pawn_wire']) for row in switches for edge in row['edges']}
        candidate_edges = {label: {pawn: edge for pawn, edge in actors.items() if (label, pawn) in selected}
                           for label, actors in edges.items()}
        candidate_edges = {label: actors for label, actors in candidate_edges.items() if actors}
        observed = command_witnesses(receiver, candidate_edges)
        io.require(selected == observed.keys() and all(observed[key] == witnesses[key] for key in selected),
                   'Candidate full commands differ from selected original commands')
    else:
        switches = plan['transition_windows']
        io.require(switches, 'Exact transition plan required')
        source_data = read_demo(source['path'])
        _, source_edits, source_unmatched = build(source_data, intents['origin'], switches)
        del source_data
    data = read_demo(receiver['path'])
    output, edits, unmatched = build(data, intents['origin'], switches, omit_plants=a.omit_plant_completion_command)
    del data
    if a.all_source_edges:
        io.require(not unmatched and selected == {(row['label'], row['pawn_wire']) for row in edits},
                   'Every selected original command must be edited exactly once')
        unmatched = pending
    else:
        io.require(edits == source_edits and unmatched == source_unmatched, 'Candidate and original command edges differ')
    a.out.mkdir()
    candidate = a.out/'candidate.dem'
    candidate.write_bytes(output)
    del output
    archive = event_rows(Path(receiver['path']))
    io.require(archive == event_rows(candidate) == original_events, 'Source events changed')
    tools = Toolset()
    for args in (['verify'], ['roundtrip', '--limit', '100000000', '--include-full-packets']):
        with (a.out/(args[0]+'.log')).open('xb') as log:
            subprocess.run([str(tools.tool('demo-writer')), *args, str(candidate)], check=True,
                           stdout=log, stderr=subprocess.STDOUT, timeout=600)
    tools.check_unchanged()
    io.require(pin_demo(source['path']) == source and pin_demo(receiver['path']) == receiver
               and io.pin(a.plan) == plan_ref and io.pin(intent_ref['path']) == intent_ref,
               'Original input, candidate or transition plan changed')
    final = pin_demo(candidate)
    receipt = dict(schema='legacy-predicted-weapon-select-diagnostic.v1', producer=io.pin(__file__), plan=plan_ref,
                   parent=receiver, candidate=final, edited_selections=edits, unmatched_edges=unmatched,
                   original_events=len(archive), all_source_edges=a.all_source_edges,
                   omitted_plant_completion_commands=a.omit_plant_completion_command,
                   native_qualified=False, promoted=False)
    report = a.out/'result.json'
    report.write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf8')
    trial_plan = dict(plan, candidate=final, input_transition_plan=plan_ref, selection_diagnostic=io.pin(report))
    (a.out/'plan.json').write_text(json.dumps(trial_plan, indent=2)+'\n', encoding='utf8')
    if a.all_source_edges:
        print(json.dumps(dict(candidate=final, edited=len(edits), unmatched=len(unmatched),
                              plant_completions=sum('attack_before' in row for row in edits))))
    else:
        print(json.dumps(dict(candidate=final, edited=edits, unmatched=unmatched)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
