"""Reproduce native-tested plant deadlines from the original command clocks."""

from collections import defaultdict
from pathlib import Path
import struct

from . import build_legacy_weapon_selection_diagnostic_v1 as selections
from .apply_current_weapon_prediction_v1 import DEADLINE_WRITER, apply_deadline, pinned_document, same_content
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import serializer_paths
from .plan_source_weapon_probes_v1 import class_and_packet_index


COMPLETION_CLOCK = 'source-completion-clock.v1'
USE = 1 << 5
DIRECTION_BUTTONS = (1 << 3, 1 << 4, 1 << 9, 1 << 10)


def checked_completion_input(base):
    """Qualify a held plant input with at most one direction-only subtick action."""
    value = selections.value
    io.require(not value(base, selections.SELECT, 0), 'Plant completion selects a weapon')
    packed = value(base, 3, 2)
    buttons = value(packed, 1, 0) if packed else None
    io.require(buttons and (buttons == USE or buttons & selections.ATTACK and not buttons & USE),
               'Held attack or Use is required at plant completion')
    steps = [(kind, step) for tag, kind, step, _ in selections.wire.fields(base)
             if tag == selections.SUBTICK_MOVE]
    if not steps:
        return
    io.require(len(steps) == 1 and steps[0][0] == 2, 'One direction-only subtick action is supported')
    fields = [(tag, kind, field) for tag, kind, field, _ in selections.wire.fields(steps[0][1])]
    io.require([(tag, kind) for tag, kind, _ in fields] == [(1, 0), (2, 0), (3, 5)],
               'A digital direction subtick with explicit timing is required')
    button, pressed, when = (item[2] for item in fields)
    changed = value(packed, 2, 0) or 0
    io.require(button in DIRECTION_BUTTONS and pressed in (0, 1) and bool(buttons & button) == bool(pressed)
               and changed & button and 0 <= struct.unpack('<f', when)[0] < 1,
               'Subtick input changes an action or differs from the recorded direction')


def completion_lead(clocks, base, rule):
    leads = [server-client for client, server in clocks]
    io.require(all(0 < lead <= 16 for lead in leads), 'Unqualified plant command lead')
    if rule == COMPLETION_CLOCK:
        checked_completion_input(base)
        horizons = [server+lead for (_, server), lead in zip(clocks, leads, strict=True)]
        io.require(all(tick < horizons[-1] for tick in horizons[:-1]),
                   'An earlier command already reaches the completion prediction horizon')
    else:
        _, attack = selections.plant_attack(base)
        io.require(len(set(leads)) == 1 and attack and attack & selections.ATTACK,
                   'Consistent source command lead and held completion attack required')
    return leads[-1]


def source_plants(source, transition, intents):
    io.require(intents['interval'] == 1/64 and transition['source'] == intents['source'] == source,
               'Exact 64 Hz source and plant intent are required')
    windows = sorted(transition['transition_windows'], key=lambda row: row['selected_switch'])
    rule = transition.get('plant_deadline_rule')
    io.require(rule in (None, COMPLETION_CLOCK), 'Unsupported source plant deadline rule')
    io.require(windows and len({row['selected_switch'] for row in windows}) == len(windows),
               'Unique source plant windows are required')
    events = selections.recorded_edges(intents, event_rows(Path(source['path'])))
    wanted = defaultdict(dict)
    for window in windows:
        label, pawn = window['selected_switch'], window['pawn_wire']
        io.require(window['start'] <= label-12, 'Plant window lacks its pre-return hold')
        for tick in range(label-10, label+1):
            wanted[tick][pawn] = None
    commands = selections.command_witnesses(source, wanted)
    for window in windows:
        label, pawn = window['selected_switch'], window['pawn_wire']
        [edge] = [edge for edge in window['edges'] if edge['label'] == label]
        outgoing, incoming = edge['outgoing'], edge['incoming']
        [hold] = [hold for hold in window['holds'] if hold['handle'] == outgoing and hold['end'] == label-1]
        io.require(hold['weapon_class'] == 'CC4' and hold['start'] <= label-12
                   and events[label][pawn]['plant'] and events[label][pawn]['incoming'] == incoming,
                   'Recorded plant must return from the exact C4 lifetime')
        clocks = []
        for tick in range(label-10, label+1):
            [command] = commands[tick, pawn]
            _, base = selections.full_command(command)
            client, server, compatible = selections.command_clock(command, base, tick, intents['origin'])
            io.require(compatible, 'Plant command clock differs from the original stream')
            clocks.append((client, server))
        lead = completion_lead(clocks, base, rule)
        event_tick = intents['origin'] + label
        yield (window, incoming, dict(label=label, pawn_wire=pawn, c4=outgoing, server_tick=event_tick,
                                      lead=lead, deadline=(event_tick+lead)/64))


def plant_windows(source, transition, intents, pose):
    plants = list(source_plants(source, transition, intents))
    runs = {row['requested_tick']: row for row in pose['running_windows']}
    io.require(len(runs) == len(plants) == len(pose['running_windows']),
               'A native observation is required for each plant window')
    schedules = []
    for window, incoming, schedule in plants:
        start = window['start']
        label, pawn, outgoing, event_tick = (schedule[name] for name in ('label', 'pawn_wire', 'c4', 'server_tick'))
        span = runs[start]
        rows = [row for row in span['rows'] if start <= row['demo_label'] <= label+4]
        returns = [row for row in rows if row['active_weapon_wire_handle'] == incoming]
        first = min(returns, key=lambda row: row['demo_label'], default=None)
        io.require(span['paused_start_label'] == start and first is not None
                   and first['demo_label'] == label and first['client_tick'] == event_tick
                   and set(range(start, label+5)) <= {row['demo_label'] for row in rows}
                   and all(row['pawn_wire_handle'] == pawn and row['observer_target_bracketed'] for row in rows)
                   and all(row['active_weapon_wire_handle'] == outgoing
                           for row in rows if label-10 <= row['demo_label'] < label),
                   'Native plant return differs from the source tick or pre-plant hold')
        io.require(any(row.get('prediction_fields', {}).get('pawn', {}).get('enabled') == 1
                       and row['prediction_fields']['weapon']['enabled'] == 1 for row in rows),
                   'Native plant capture must observe active TrueView prediction')
        schedules.append(schedule)
    return schedules


def checked_inputs(source, receiver, reference):
    validation = pinned_document(reference)
    io.require(validation['schema'] == 'independent-current-body-and-plant-validation.v1'
               and validation['source'] == source and validation['native_playback_qualified'] is True
               and validation['four_plant_returns_qualified'] is True,
               'Checked full-match plant and playback evidence is required')
    deadline = pinned_document(validation['edits'])
    score = pinned_document(validation['corrected_plant_sample'])
    transition = pinned_document(deadline['plan'])
    intents = pinned_document(transition['source_intents'])
    pose = pinned_document(score['capture'])
    capture_plan = pinned_document(score['plan'])
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    output = deadline['candidate']
    io.require(deadline['schema'] == 'independent-plant-prediction-deadline.v1'
               and deadline['source'] == source and deadline['parent'] == transition['candidate'] == receiver
               and output == validation['candidate'] == score['candidate'] == pose['demo']
               and pin_demo(output['path']) == output
               and pose['weapon_probe_plan'] == score['plan']
               and capture_plan == dict(transition, candidate=output, plant_deadline_trial=validation['edits'])
               and deadline['original_events'] == validation['source_events']
               and deadline['non_entity_messages_exact'] is True,
               'Body receiver, plant edits and native capture must describe the same candidate')
    writer = deadline['writer']
    io.require(writer['sha256'] == DEADLINE_WRITER and io.pin(writer['path']) == writer,
               'Reviewed C4 field writer required')
    io.require(pose['state'] == 'observations_collected' and not pose['failures']
               and pose['modules']['client.dll']['sha256'] == client['sha256'] == CLIENT_SHA
               and pose['demo_prediction_control']['actual'] == 1 and pose['demo_prediction_control_restored']
               and pose['frame_time_controls_restored'] and pose['fps_limit_controls_restored']
               and pose['owned_process_closed'] and pose['process_exit_code'] == 0 and pose['alias_removed']
               and pose['frames_saved'] == 0 and score['frames_saved'] == 0
               and score['exact_switches'] == validation['exact_plant_returns'],
               'Closed frame-free native prediction capture on the installed client required')
    schedules = plant_windows(source, transition, intents, pose)
    io.require(schedules == deadline['schedules'] and len(schedules) == score['exact_switches'],
               'Verified deadlines must agree with the original source commands and native playhead')
    playback_evidence = validation['native_playback']
    playback = checked_playback(output, Path(playback_evidence['report']['path']),
                                Path(playback_evidence['plan']['path']))
    io.require(playback == playback_evidence, 'Native plant playback transcript changed')
    return dict(reference=reference, validation=validation, source=source, receiver=receiver,
                deadline=deadline, intents=intents, schedules=schedules, playback=playback,
                inputs=(deadline['plan'], transition['source_intents'], score['capture'], score['plan'], client))


def apply(receiver, evidence, out):
    io.require(same_content(receiver, evidence['receiver']), 'Rebuilt body receiver differs from native evidence')
    original = Path(receiver['path'])
    schema_reader = evidence['intents']['extra_tools']['schema_reader']
    io.require(io.pin(schema_reader['path']) == schema_reader, 'Source serializer reader changed')
    classes, _ = class_and_packet_index(original)
    field = serializer_paths(schema_reader['path'], original, 'CC4', ['m_fArmedTime'])['m_fArmedTime']
    expected = [dict(tick=label, entity_index=row['c4'] & 16383, serial=row['c4'] >> 14,
                     class_id=classes['CC4'], field_path=field, value=dict(type='f32', value=row['deadline']))
                for row in evidence['schedules'] for label in range(row['label']-10, row['label'])]
    deadline = evidence['deadline']
    io.require(expected == deadline['writes'] and sorted({row['tick'] for row in expected}) == deadline['changed_labels'],
               'Verified C4 field writes differ from the source deadlines')
    out.mkdir()
    output = apply_deadline(original, expected, deadline, evidence['source'], out)
    return output, dict(validation=evidence['reference'], deadline_writes=len(expected),
                        exact_plant_returns=len(evidence['schedules']))
