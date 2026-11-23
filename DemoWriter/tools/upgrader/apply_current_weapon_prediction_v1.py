"""Replay the native-tested weapon prediction repair on a current body build."""

import json
from pathlib import Path
import subprocess

from . import build_legacy_weapon_selection_diagnostic_v1 as selections
from .apply_bounded_timing_timeline_v1 import retire
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import serializer_paths
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index


SCHEMA = 'verified-current-weapon-prediction.v1'
DEADLINE_WRITER = 'D22E5049E1B282D733934006E04B14D5AB89459B90CAA911CF740636E9FC947A'


def pinned_document(reference):
    ref, data = document(reference['path'])
    io.require(ref == reference, 'Current weapon prediction evidence changed')
    return data


def same_content(actual, expected):
    return dict(actual, path=expected['path']) == expected


def checked_inputs(source, receiver, reference):
    plan = pinned_document(reference)
    io.require(plan['schema'] == SCHEMA, 'Verified current weapon prediction plan required')
    deadline = pinned_document(plan['deadline'])
    select_plan = pinned_document(deadline['parent_plan'])
    selection = pinned_document(select_plan['selection_diagnostic'])
    transition = pinned_document(selection['plan'])
    intents = pinned_document(transition['source_intents'])
    output = deadline['candidate']
    io.require(deadline['schema'] == 'r22-c4-field-diagnostic.v1'
               and deadline['mode'] == 'prediction-lead-deadline-full-command'
               and selection['schema'] == 'legacy-predicted-weapon-select-diagnostic.v1'
               and not selection.get('all_source_edges', False)
               and all('selector' in row for row in selection['edited_selections'])
               and transition['source'] == select_plan['source'] == intents['source'] == source
               and same_content(selection['parent'], receiver)
               and selection['parent'] == transition['candidate']
               and select_plan['candidate'] == deadline['parent'] == selection['candidate'],
               'Source, body, selector and C4 receipts must describe the same candidate chain')
    io.require(pin_demo(output['path']) == output, 'Native-tested prediction candidate changed')
    writer = deadline['writer']
    io.require(writer['sha256'] == DEADLINE_WRITER and io.pin(writer['path']) == writer,
               'Reviewed C4 field writer required')

    playback = checked_playback(output, Path(plan['playback']['path']), Path(plan['seeks']['path']))
    io.require(playback['report'] == plan['playback'] and playback['plan'] == plan['seeks'],
               'Prediction playback evidence changed')
    pose = pinned_document(plan['pose'])
    io.require(pose['demo'] == output and pose['state'] == 'observations_collected'
               and pose['modules']['client.dll']['sha256'] == CLIENT_SHA
               and pose['demo_prediction_control']['actual'] == 1
               and pose['demo_prediction_control_restored'] is True
               and pose['owned_process_closed'] is True and pose['process_exit_code'] == 0
               and pose['frames_saved'] == 0 and not pose['failures'],
               'Closed numeric C4 capture on the installed client required')

    writes = deadline['writes']
    io.require(len(writes) == 10, 'Ten verified pre-plant deadline publications required')
    tick = writes[-1]['tick'] + 1
    [window] = [item for item in transition['transition_windows'] if item['selected_switch'] == tick]
    [edge] = [item for item in window['edges'] if item['label'] == tick]
    pawn, c4 = window['pawn_wire'], edge['outgoing']
    holds = {h['handle']: h for h in window['holds']}
    io.require(holds[c4]['weapon_class'] == 'CC4' and holds[c4]['end'] == tick-1
               and holds[edge['incoming']]['start'] == tick
               and window['start'] <= tick-12, 'Exact C4 return window required')
    events = event_rows(Path(source['path']))
    source_edges = selections.recorded_edges(intents, events)
    io.require(source_edges[tick][pawn]['plant'], 'Recorded plant and same-actor weapon return required')

    wanted = {label: {pawn: None} for label in range(tick-10,tick+1)}
    commands = selections.command_witnesses(source, wanted)
    leads = set()
    for label in wanted:
        [command] = commands[label, pawn]
        _, base = selections.full_command(command)
        client, server, compatible = selections.command_clock(command, base, label, intents['origin'])
        io.require(compatible, 'Plant command clocks must agree with the original stream')
        leads.add(server-client)
    [lead] = list(leads)
    _, completion = selections.full_command(commands[tick, pawn][0])
    _, attack = selections.plant_attack(completion)
    io.require(0 < lead <= 16 and attack and attack & selections.ATTACK,
               'Consistent pre-plant lead and original completion attack required')

    [span] = [item for item in pose['running_windows'] if item['requested_tick'] == window['start']]
    rows = span['rows']
    first = next((row for row in rows if row['active_weapon_wire_handle'] == edge['incoming']), None)
    event_clock = intents['origin'] + tick
    io.require(first is not None and first['demo_label'] == tick and first['client_tick'] == event_clock
               and set(range(tick-10,tick+5)) <= {row['demo_label'] for row in rows},
               'Native C4 capture must resolve the original switch and adjoining labels')
    io.require(all(row['active_weapon_wire_handle'] == c4 for row in rows
                   if tick-10 <= row['demo_label'] < tick), 'C4 must remain held through the pre-plant window')
    capture = dict(switch_label=tick, client_tick=event_clock, samples=len(rows),
                   peak_c4_grip=max(row['weapon_root_to_pawn_wpn_distance'] for row in rows
                                    if row['active_weapon_wire_handle'] == c4),
                   peak_switch_joint_step=max(row['root_relative_max_joint_step'] for row in rows
                       if tick-1 <= row['demo_label'] <= tick+4 and 'root_relative_max_joint_step' in row))
    return dict(reference=reference, plan=plan, transition=transition, intents=intents, selection=selection,
                deadline=deadline, tick=tick, c4=c4, clock=event_clock, lead=lead, playback=playback, capture=capture)


def apply_deadline(original, expected, deadline, source, out):
    schedule = out/'deadline-schedule.json'
    schedule.write_text(json.dumps(dict(writes=expected), indent=2)+'\n', encoding='utf8')
    final = out/'candidate.dem'
    subprocess.run([deadline['writer']['path'], str(original), str(schedule), str(final)],
                   check=True, timeout=180)
    result = pin_demo(final)
    io.require(same_content(result, deadline['candidate']), 'Rebuilt prediction candidate differs from native evidence')
    events = event_rows(Path(source['path']))
    io.require(len(events) == deadline['original_events'] and events == event_rows(final),
               'Weapon prediction repair changed recorded events')
    tools = Toolset()
    for args in (['verify'], ['roundtrip', '--limit', '100000000', '--include-full-packets']):
        with (out/(args[0]+'.log')).open('xb') as log:
            subprocess.run([str(tools.tool('demo-writer')), *args, str(final)], check=True,
                           stdout=log, stderr=subprocess.STDOUT, timeout=180)
    tools.check_unchanged()
    return result


def apply(receiver, evidence, out):
    out.mkdir()
    source = evidence['transition']['source']
    intents = evidence['intents']
    original = Path(receiver['path'])
    intermediate = out/'selection.dem'
    selection = evidence['selection']
    deadline = evidence['deadline']
    try:
        output, edits, skipped = selections.build(read_demo(original), intents['origin'],
                                                  evidence['transition']['transition_windows'])
        intermediate.write_bytes(output)
        del output
        io.require(edits == selection['edited_selections'] and skipped == selection['unmatched_edges']
                   and same_content(pin_demo(intermediate), selection['candidate']),
                   'Rebuilt weapon selectors differ from the native-tested input')

        schema_reader = intents['extra_tools']['schema_reader']
        io.require(io.pin(schema_reader['path']) == schema_reader, 'Source serializer reader changed')
        classes, _ = class_and_packet_index(intermediate)
        [field] = serializer_paths(schema_reader['path'],intermediate,'CC4',['m_fArmedTime']).values()
        tick, c4 = evidence['tick'], evidence['c4']
        expected = [dict(tick=label, entity_index=c4 & 16383, serial=c4 >> 14, class_id=classes['CC4'],
                         field_path=field, value=dict(type='f32', value=(evidence['clock']+evidence['lead'])/64))
                    for label in range(tick-10,tick)]
        io.require(intents['interval'] == 1/64 and deadline['writes'] == expected,
                   'Verified deadline writes must agree with the source event and command clocks')
        result = apply_deadline(intermediate, expected, deadline, source, out)
        return result, dict(plan=evidence['reference'], pose=evidence['plan']['pose'],
                            selection_edits=len(edits), deadline_writes=len(expected), plant=evidence['capture'])
    finally:
        if intermediate.exists():
            retire(intermediate,out)
