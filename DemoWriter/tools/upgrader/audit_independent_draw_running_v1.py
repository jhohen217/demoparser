"""Measure source-clock-bound native attachment and body continuity at independent AWP draws."""

import argparse
from collections import Counter
import json
import mmap
from pathlib import Path

from .audit_draw_running_v1 import ROTATION, window_summary
from .audit_knife_draw_continuity_2000947_v1 import boundary_measurements
from .audit_running_pose_v1 import packet_server_clock
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v3 import document
from .plan_source_weapon_probes_v1 import scalar


def audit_window(window, approved, observed, packet_clock):
    switch = approved['tick']
    start = switch-8
    handle = approved['pawn'] | (approved['serial'] << 14)
    io.require(window['requested_tick'] == window['paused_start_label'] == start
               and window['timescale'] == .25 and window['paused_end_clock_matches_console']
               and window['paused_end_console_labels'][0] >= switch+31,
               'Full console-calibrated draw interval required')
    actor, = observed['actors']
    io.require(observed['actual_paused_console_label'] == start and observed['console_label_stable']
               and observed['observer_target_bracketed'] and actor['source_wire_handle'] == handle,
               'Exact source pawn and initial knife observation required')
    rows = window['rows']
    io.require(rows and all(r['pawn_wire_handle'] == handle for r in rows), 'Only the followed source pawn may contribute')
    before, after = approved['previous_handle'], approved['new_handle']
    signals = {r['label']:scalar(r['source_fields']['m_hActiveWeapon']) for r in approved['rows']}
    io.require(list(signals) == list(range(start, switch+32))
               and all(value == (before if label < switch else after) for label, value in signals.items()),
               'Source draw handles must be known throughout the interval')
    state = dict(switch=switch, prior=before, incoming=after)
    summary = window_summary(window, state, (-8,31), 1., packet_clock)
    mismatches = []
    agreed = Counter()
    for row in rows:
        display = row['demo_label']
        if display not in signals:
            continue
        simulated = packet_clock.get(row['client_tick'])
        active = row['active_weapon_wire_handle']
        label_match = active == signals[display]
        sim_match = simulated in signals and active == signals[simulated]
        agreed['console_label_handle_agrees'] += label_match
        agreed['native_packet_handle_agrees'] += sim_match
        agreed['native_packet_label_in_focus'] += simulated in signals
        if not label_match or not sim_match:
            mismatches.append(dict(display_label=display, native_packet_label=simulated,
                                   active=active, expected_display=signals[display],
                                   expected_native=signals.get(simulated), angle=row[ROTATION]))
    edges = boundary_measurements(window, [switch+i for i in (-1,0,1,2)])
    steps = [row['label_boundary'] for row in rows if start < row['demo_label'] <= switch+31
             and row.get('label_boundary',{}).get('label_delta') == 1
             and row['label_boundary'].get('previous_pawn_lifetime_and_model_match')]
    return dict(pawn=approved['pawn'], wire=handle, match_third=approved['third'],
                summary=summary, clock_matches=dict(agreed), handle_mismatches=mismatches,
                adjacent_label_steps=len(steps), source_boundary_steps=edges,
                peak_root_relative_bone_step=max((r['root_relative_max_bone_step'] for r in steps),default=None))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ('plan', 'native', 'out'):
        parser.add_argument('--'+option, type=Path, required=True)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    plan_ref, plan = io.document(args.plan)
    source_ref, source = io.document(plan['draw_audit']['path'])
    native_ref, native = document(args.native)
    io.require(source_ref == plan['draw_audit'] and source['candidate'] == plan['candidate']
               and native['demo'] == plan['candidate'] and native['weapon_probe_plan'] == plan_ref
               and pin_demo(plan['candidate']['path']) == plan['candidate'], 'Exact native and source plan required')
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['owned_process_closed'] and native['process_exit_code'] == 0 and native['alias_removed']
               and native['source_unchanged'] and native['runtime_unchanged'] and native['source_plan_unchanged']
               and native['fps_limit_controls_restored'] and native['demo_prediction_control_restored']
               and native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] == 0
               and not native['dll_injection'], 'Closed numeric-only capture required')
    io.require(native['requested_probe_ticks'] == plan['running_starts']
               and native['requested_observer_modes'] == [3] and native['exact_seek'] and native['label_boundaries'],
               'All exact chase start labels required')
    labels = {row['label'] for w in source['windows'] for row in w['rows']}
    with Path(native['demo']['path']).open('rb') as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as demo:
        clock = packet_server_clock(demo,labels)
    result = [audit_window(w, src, obs, clock)
              for w,src,obs in zip(native['running_windows'], source['windows'], native['samples'], strict=True)]
    io.require(all(io.pin(r['path']) == r for r in (plan_ref, source_ref, native_ref))
               and pin_demo(plan['candidate']['path']) == plan['candidate'], 'Input changed')
    report = dict(schema='independent-awp-draw-running-audit.2000947.v1', producer=io.pin(__file__),
                  source=source_ref, native=native_ref, plan=plan_ref, candidate=plan['candidate'], windows=result,
                  source_packet_clock=clock, observed_source_draws=len(result),
                  settling_threshold_units=1., reference_pose_or_rendered_accuracy_qualified=False,
                  frames_saved=0, conversion_qualified=False, promoted=False)
    with args.out.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(report,stream,indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),windows=len(result),
                          sampled_frames=sum(r['summary']['frames_in_focus'] for r in result))))


if __name__ == '__main__':
    main()
