"""Isolate predicted legacy weapon selections while retaining authoritative packet state."""

import argparse
from collections import defaultdict
import json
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


def value(msg, tag, kind):
    results = [val for number, wt, val, _ in wire.fields(msg) if (number, wt) == (tag, kind)]
    io.require(len(results) <= 1, 'Duplicate user-command field')
    return results[0] if results else None


def edit_commands(message, label, origin, wanted, edited):
    output = bytearray()
    for tag, kind, command, raw in wire.fields(message):
        if (tag, kind) == (1, 2):
            usercmd = value(command, 1, 2)
            base = value(usercmd, 1, 2) if usercmd else None
            pawn = value(base, 14, 0) if base else None
            selected = value(base, SELECT, 0) if pawn in wanted else None
            incoming = wanted.get(pawn)
            if selected and selected == incoming & 16383:
                client, server = value(command, 5, 0), value(command, 4, 0)
                io.require(value(command, 6, 2) is None and server == origin+label and
                           client == value(base, 2, 0) and type(client) is int and client < server,
                           'Exact full legacy command with a client-side selection lead required')
                new_base = b''.join(raw for tag, kind, _, raw in wire.fields(base) if (tag, kind) != (SELECT, 0))
                new_usercmd = wire.edit_field(usercmd, 1, 2, lambda _: new_base)
                replacement = wire.edit_field(command, 1, 2, lambda _: new_usercmd)
                raw = wire.encvar(10) + wire.encvar(len(replacement)) + replacement
                edited.append(dict(label=label, pawn_wire=pawn, incoming=incoming, selector=selected,
                                   client_tick=client, server_tick=server))
        output.extend(raw)
    return bytes(output)


def edit_packet(packet, label, origin, wanted, edited):
    def update(stream):
        output = bitarray(endian='little')
        source = bitarray(endian='little')
        source.frombytes(stream)
        consumed = 0
        for message_type, body, bits, _ in wire.messages(stream):
            consumed += len(bits)
            if message_type == USER_COMMANDS:
                new = edit_commands(body, label, origin, wanted, edited)
                if new != body:
                    bits = _encode_network_message(message_type, new)
            output.extend(bits)
        output.extend(source[consumed:])
        return output.tobytes()

    return wire.edit_field(packet, 3, 2, update)


def build(data, origin, switches):
    by_label = defaultdict(dict)
    for window in switches:
        for edge in window['edges']:
            pawn, label = window['pawn_wire'], edge['label']
            io.require(pawn not in by_label[label], 'Duplicate source weapon edge')
            by_label[label][pawn] = edge['incoming']
    output, offsets, edited = bytearray(data[:16]), {}, []
    for frame in wire.frames(data):
        offset, command, label, _, raw = frame
        offsets[offset] = len(output)
        if command & ~64 == 7 and label in by_label:
            packet = payload(frame)
            new = edit_packet(packet, label, origin, by_label[label], edited)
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args(argv)
    fresh_directory(a.out)
    plan_ref, plan = document(a.plan)
    intent_ref, intents = document(plan['source_intents']['path'])
    receiver = plan['candidate']
    io.require(intent_ref == plan['source_intents'] and intents['source'] == plan['source'] and
               pin_demo(receiver['path']) == receiver and plan['transition_windows'], 'Exact transition plan required')
    source_data = read_demo(plan['source']['path'])
    _, source_edits, source_unmatched = build(source_data, intents['origin'], plan['transition_windows'])
    del source_data
    data = read_demo(receiver['path'])
    output, edits, unmatched = build(data, intents['origin'], plan['transition_windows'])
    io.require(edits == source_edits and unmatched == source_unmatched, 'Candidate and original command edges differ')
    a.out.mkdir()
    candidate = a.out/'candidate.dem'
    candidate.write_bytes(output)
    archive = event_rows(Path(receiver['path']))
    io.require(archive == event_rows(candidate) == event_rows(Path(plan['source']['path'])), 'Source events changed')
    tools = Toolset()
    for args in (['verify'], ['roundtrip', '--limit', '100000000', '--include-full-packets']):
        run = subprocess.run([str(tools.tool('demo-writer')), *args, str(candidate)], check=True,
                             capture_output=True, timeout=180)
        (a.out/(args[0]+'.log')).write_bytes(run.stdout+run.stderr)
    tools.check_unchanged()
    final = pin_demo(candidate)
    receipt = dict(schema='legacy-predicted-weapon-select-diagnostic.v1', producer=io.pin(__file__), plan=plan_ref,
                   parent=receiver, candidate=final, edited_selections=edits, unmatched_edges=unmatched,
                   original_events=len(archive), native_qualified=False, promoted=False)
    report = a.out/'result.json'
    report.write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf8')
    trial_plan = dict(plan, candidate=final, input_transition_plan=plan_ref, selection_diagnostic=io.pin(report))
    (a.out/'plan.json').write_text(json.dumps(trial_plan, indent=2)+'\n', encoding='utf8')
    print(json.dumps(dict(candidate=final, edited=edits, unmatched=unmatched)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
