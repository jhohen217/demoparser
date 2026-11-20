"""Compare continuous r22 knife-to-weapon draws across the two recipe paths."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .audit_draw_running_v1 import window_summary
from .audit_running_pose_v1 import packet_server_clock
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document
from .project_continuous_body_aim_v1 import io, pinned_document
from .source_state_deltas_v1 import expand, verify


def boundary_measurements(window, edges):
    boundaries = {}
    for label in edges:
        crossings = [(before, row) for before, row in zip(window['rows'], window['rows'][1:])
                     if row['demo_label'] == label and before['demo_label'] == label-1
                     and row.get('previous_demo_label') == label-1 and row.get('previous_pawn_lifetime_and_model_match')]
        io.require(len(crossings) <= 1, 'Running pose label may only cross once')
        if not crossings:
            boundaries[label] = None
            continue
        (before, row), = crossings
        boundaries[label] = {key: row[key] for key in (
            'client_tick', 'active_weapon_wire_handle', 'weapon_model', 'root_relative_max_bone_step',
            'root_relative_max_bone', 'root_relative_max_angle_degrees', 'world_root_step',
        )}
        boundaries[label]['previous_client_tick'] = before['client_tick']
    return boundaries


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('construction', 'previous', 'captures', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase run comparison required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    build_ref, build = document(args.construction)
    prev_ref, prev = document(args.previous)
    plan = pinned_document(build['emission_plan'])
    io.require(plan['prior_plan'] == prev['emission_plan'] and build['previous_high1_payload_digests_preserved'],
               'Expanded demo and its exact before control required')
    source = pinned_document(pinned_document(plan['role_audit'])['original'])
    clocks = [(r['label'], r['server_tick']) for r in source['clock']]
    demos = dict(prior=prev['candidate'], expanded=build['candidate'])
    io.require(all(pin_demo(r['path']) == r for r in demos.values()), 'Exact role demos required')
    results = []
    environment = None
    for target in plan['actors']:
        labels = target['added_draw_labels']
        if not labels:
            continue
        actor = target['actor']
        first, last = min(labels), max(labels)
        io.require(labels == list(range(first, last+1)), 'Contiguous tested draw required')
        source_row, = [r for r in source['actors'] if r['actor'] == actor]
        catalog = pinned_document(source_row['catalog'])
        verify(catalog['records'], clocks, catalog['source_digest'], len(clocks))
        signals = {t: row['m_hActiveWeapon'] for t, _, row in expand(catalog['records'], clocks)
                   if first-8 <= t <= last+32 and row['m_lifeState'] == 0}
        prior, incoming = signals[first-1], signals[first]
        io.require(prior != incoming and all(signals[t] == incoming for t in range(first, last+6)),
                   'One uninterrupted source weapon switch required')
        switch = dict(switch=first, prior=prior, incoming=incoming)
        roles = {}
        for role, demo in demos.items():
            path = args.captures/f"{actor['pawn']}-{role}-running"/'result.json'
            ref, native = native_document(path)
            io.require(native['demo'] == demo and native['state'] == 'observations_collected' and not native['failures']
                       and native['process_exit_code'] == 0 and native['owned_process_closed'] and native['alias_removed']
                       and native['source_unchanged'] and native['runtime_unchanged'] and native['adapter_sources_unchanged']
                       and native['fps_limit_controls_restored'] and native['demo_prediction_control_restored']
                       and native['demo_prediction_control']['actual'] == 1 and native['frames_saved'] == 0
                       and native['process_memory_writes'] == 0 and not native['dll_injection'],
                       'Closed numeric-only runtime with restored settings required')
            observed_environment = (native['runtime'], native['adapter_sources'])
            if environment is None:
                environment = observed_environment
            io.require(environment == observed_environment, 'Same reader and client required')
            window, = native['running_windows']
            io.require(window['paused_start_label'] == first-8 and window['timescale'] == .25 and
                       native['selected_pawns'] == [actor['pawn']], 'Exact pre-draw playback start required')
            packet_clock = packet_server_clock(Path(demo['path']).read_bytes(), signals)
            focused = [r for r in window['rows'] if first-2 <= r['demo_label'] <= last+8]
            io.require(focused and all(row['pawn_wire_handle'] == actor['pawn_wire'] for row in focused),
                       'Exact player lifetime throughout the draw required')
            unexpected = Counter(row['active_weapon_wire_handle'] for row in focused
                                 if row['active_weapon_wire_handle'] not in (prior, incoming))
            raw_mismatches = [dict(display_label=row['demo_label'], source_label=packet_clock[row['client_tick']],
                                   expected=signals[packet_clock[row['client_tick']]], observed=row['active_weapon_wire_handle'])
                              for row in focused if row['client_tick'] in packet_clock and
                              signals[packet_clock[row['client_tick']]] != row['active_weapon_wire_handle']]
            roles[role] = dict(observation=ref, frame_summary=window_summary(window, switch, (-2, last-first+8),
                                                                            1., packet_clock),
                               unexpected_handles=dict(unexpected), native_packet_handle_mismatches=raw_mismatches,
                               boundary_pose=boundary_measurements(window, (first, last+1)))
        results.append(dict(actor=actor, first=first, last=last, roles=roles))
    io.require(results and all(io.pin(role['observation']['path']) == role['observation']
                              for row in results for role in row['roles'].values()), 'Running evidence changed')
    result = dict(schema='r22-running-knife-draw-continuity.2000947.v1', producer=io.pin(__file__),
                  construction=build_ref, previous=prev_ref, cases=results, frames_saved=0,
                  measured_boundary_steps_are_frame_samples=True, genuine_draw_accuracy_qualified=False,
                  conversion_qualified=False)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__ == '__main__':
    main()
