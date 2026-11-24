"""Rebuild and check the current-client end of the weapon presentation chain."""

from pathlib import Path
import subprocess

from . import build_metadata_ablation_v1 as metadata
from . import validate_light_probe_binding_v1 as light_probes
from .apply_bounded_timing_timeline_v1 import check_envelope, retire
from .apply_current_plant_deadlines_v1 import source_plants
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, read_demo
from .external_cs2_upgrader_v1 import event_rows
from .extract_legacy_action_intents_v1 import serializer_paths
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .replay_current_body_chain_v1 import read_retained, same_demo
from .restore_movement_render_gate_v1 import reviewed_tools


FIELDS = {'metadata_trial', 'transition', 'native_plants', 'playback', 'seek_plan', 'native_hud', 'hud_plan'}


def target_protocol(steam_inf):
    ref, raw = io.opened(steam_inf['path'], keep=True)
    io.require(ref == steam_inf, 'Installed CS2 version changed')
    version, = [line.partition('=')[2] for line in raw.decode('utf8').splitlines()
                if line.startswith('PatchVersion=')]
    parts = version.split('.')
    io.require(len(parts) == 4 and all(part.isascii() and part.isdecimal() for part in parts),
               'Numeric installed CS2 patch version required')
    return int(''.join(parts))


def plant_evidence(plants, report, target, client):
    io.require(report['demo'] == target and report['modules']['client.dll']['sha256'] == client['sha256']
               and report['state'] == 'observations_collected' and not report['failures']
               and report['demo_prediction_control']['actual'] == 1
               and report['demo_prediction_control_restored'] and report['frame_time_controls_restored']
               and report['owned_process_closed'] and report['process_exit_code'] == 0
               and report['source_unchanged'] and report['runtime_unchanged'] and report['alias_removed']
               and report['adapter_sources_unchanged'] and not report['dll_injection']
               and report['frames_saved'] == report['process_memory_writes'] == report['engine_function_calls'] == 0,
               'Closed frame-free prediction capture on the exact final demo and current client required')
    windows = report['continuous_opening']['windows']
    io.require(len(windows) == len(plants), 'Native evidence must cover every source plant return')
    scores = []
    for (window, incoming, schedule), case in zip(plants, windows, strict=True):
        edge, pawn, c4, clock, deadline = (schedule[key] for key in
                                          ('label', 'pawn_wire', 'c4', 'server_tick', 'deadline'))
        io.require((case['start'], case['edge'], case['pawn'], case['outgoing'], case['incoming'])
                   == (window['start'], edge, pawn, c4, incoming), 'Native plant window identity differs')
        rows = case['rows']
        keys = [(row['label'], row['frame']) for row in rows]
        io.require(keys == sorted(set(keys)) and len(keys) == 68
                   and set(range(edge-10, edge+5)) <= {row['label'] for row in rows}
                   and all(row['pawn_predictable'] == row['weapon_predictable'] == 1
                           and row['held'] == (c4 if row['label'] < edge else incoming) for row in rows),
                   'Complete predicted C4 hold and return phases required')
        held = [row for row in rows if row['held'] == c4]
        first = rows[len(held)]
        io.require((first['label'], first['client_tick']) == (edge, clock) and held[-1]['deadline'] == deadline,
                   'Native C4 deadline or return clock differs from the original commands')
        scores.append(dict(label=edge, client_tick=clock, pawn=pawn, c4=c4, incoming=incoming,
                           deadline=deadline, predicted_phases=len(rows),
                           peak_c4_anchor_gap=max(row['anchor_distance'] for row in held)))
    return scores


def checked_trials(source, plan):
    io.require(plan.keys() == FIELDS, 'Complete current-client presentation evidence required')
    trial = read_retained(plan['metadata_trial'])
    envelope = trial['envelope']
    io.require(trial['schema'] == 'metadata-ablation-diagnostic.v1'
               and trial['producer'] == io.pin(metadata.__file__)
               and trial['wire_producer'] == io.pin(metadata.wire.__file__)
               and trial['header_protocol'] == trial['server_protocol'] and trial['dedicated'] is None
               and envelope['entity_and_animation_bits_exact'] is True
               and envelope['packet_clocks_exact'] is True,
               'Reviewed header and ServerInfo protocol repair required')
    transition = read_retained(plan['transition'])
    intents_ref = transition['source_intents']
    plants = list(source_plants(source, transition, read_retained(intents_ref)))
    return trial, plants, intents_ref


def rebuild(source, receiver, trial, plants, events, out):
    """Apply source-derived deadlines and reproduce the native-tested protocol update."""
    tools = reviewed_tools()
    classes, _ = class_and_packet_index(receiver['path'])
    field = serializer_paths(tools['schema']['path'], Path(receiver['path']), 'CC4', ('m_fArmedTime',))['m_fArmedTime']
    writes = [dict(tick=tick, entity_index=s['c4'] & 16383, class_id=classes['CC4'], serial=s['c4'] >> 14,
                   field_path=field, value=dict(type='f32', value=s['deadline']))
              for _, _, s in plants for tick in range(s['label']-10, s['label'])]
    labels = {row['tick'] for row in writes}
    io.require(len(writes) == len(labels), 'Plant deadlines must select disjoint ordinary packets')
    out.mkdir()
    intermediate, final = out/'deadline.dem', out/'candidate.dem'
    success = False
    try:
        schedule = dump(out/'deadline-schedule.json', dict(writes=writes))
        with (out/'deadline-writer.log').open('xb') as log:
            subprocess.run([tools['writer']['path'], '--replace-existing-delta-writes', receiver['path'],
                            schedule['path'], intermediate], check=True, stdout=log, stderr=subprocess.STDOUT,
                           timeout=300)
        io.require(same_demo(pin_demo(intermediate), trial['source']), 'Rebuilt deadlines differ from native receiver')
        changed, frames = check_envelope(receiver['path'], intermediate, min(labels), ordinary_ticks=labels)
        io.require(changed == len(writes), 'Every scheduled C4 packet must change exactly once')
        protocol = trial['header_protocol']
        data, envelope = metadata.rewrite(read_demo(intermediate), header_protocol=protocol, server_protocol=protocol)
        io.require(envelope == trial['envelope'] and envelope['frames'] == frames,
                   'Rebuilt protocol envelope differs from native evidence')
        with final.open('xb') as stream:
            stream.write(data)
        del data
        output = pin_demo(final)
        io.require(same_demo(output, trial['candidate']), 'Final output differs from native evidence')
        source_events = event_rows(Path(source['path']))
        io.require(len(source_events) == events and source_events == event_rows(final), 'Final output changed source events')
        for args in (['verify'], ['roundtrip', '--limit', '100000000', '--include-full-packets']):
            with (out/(args[0]+'.log')).open('xb') as log:
                subprocess.run([tools['schema']['path'], *args, final], check=True, stdout=log,
                               stderr=subprocess.STDOUT, timeout=420)
        light = out/'light-probe-binding.json'
        light_probes.main([str(final), '--sha256', output['sha256'], '--out', str(light)])
        io.require(pin_demo(receiver['path']) == receiver
                   and all(io.pin(ref['path']) == ref for ref in tools.values()), 'Presentation input or tool changed')
        success = True
        return output, dict(protocol=protocol, metadata_envelope=envelope, deadline_schedule=schedule,
                            deadline_writes=len(writes), light_probe_binding=io.pin(light))
    finally:
        if intermediate.is_file():
            retire(intermediate, out)
        if not success and final.is_file():
            retire(final, out)
