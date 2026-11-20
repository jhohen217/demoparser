"""Compare independent draw offsets with genuinely recorded AWP draws on the same client."""

import argparse
import json
import mmap
from pathlib import Path

from .audit_draw_running_v1 import window_summary
from .audit_running_pose_v1 import packet_server_clock
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v3 import document


def summarize(summary):
    switch = summary['source']['switch']
    first = summary['first_incoming_observed']
    settle = summary['first_subsequent_label_with_only_close_samples']
    incoming = summary['source']['incoming']
    packet = next((row['label'] for row in summary['samples_by_client_packet_label']
                   if any(handle['wire'] == incoming for handle in row['handles'])), None)
    return dict(label=switch, samples=summary['frames_in_focus'],
                unsampled_labels=summary['unsampled_labels'],
                first_awp_tick=first-switch if first is not None else None,
                first_awp_packet_tick=packet-switch if packet is not None else None,
                first_awp_offset=summary['at_first_incoming_distance'],
                peak_awp_offset=summary['incoming_distance'][1] if summary['incoming_distance'] else None,
                observed_settle_tick=settle-switch if settle is not None else None,
                observed_settle_after_first_awp=settle-first if settle is not None and first is not None else None)


def control_result(plan_path, native_path, runtime):
    plan_ref, plan = io.document(plan_path)
    native_ref, native = document(native_path)
    io.require(plan['schema'] == 'genuine-awp-draw-control-plan.2000947.v1'
               and native['demo'] == plan['demo'] == pin_demo(plan['demo']['path'])
               and native['runtime'] == runtime and native['source_roster'] == plan['recording']
               and native['recording_provenance']['kind'] == 'genuine',
               'Genuine recorded control on the same installed client required')
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['owned_process_closed'] and native['process_exit_code'] == 0
               and native['source_unchanged'] and native['runtime_unchanged']
               and native['demo_prediction_control_restored'] and native['fps_limit_controls_restored']
               and native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] == 0
               and not native['dll_injection'], 'Closed numeric-only control required')
    labels = {t for row in plan['cases'] for t in range(row['start'], row['switch']+32)}
    with Path(plan['demo']['path']).open('rb') as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        clocks = packet_server_clock(data,labels)
    windows = []
    for row, window in zip(plan['cases'],native['running_windows'],strict=True):
        io.require(window['paused_start_label'] == row['start'] and window['timescale'] == .25
                   and window['paused_end_console_labels'][0] >= row['switch']+31
                   and all(r['pawn'] == plan['pawn'] for r in window['rows']), 'Complete genuine draw interval required')
        io.require(all(r['weapon_model'] == 'weapons/models/awp/weapon_snip_awp.vmdl'
                       for r in window['rows'] if r['active_weapon_wire_handle'] == row['incoming']),
                   'Incoming AWP scenes differ from the recorded weapon')
        summary = window_summary(window, row, (row['start']-row['switch'],31), 1., clocks)
        windows.append(dict(full_knife_hold_ticks=row['full_knife_hold_ticks'],
                            measurement=summarize(summary), sample_spans=summary))
    io.require(all(io.pin(r['path']) == r for r in (plan_ref,native_ref)), 'Control inputs changed')
    return dict(plan=plan_ref,native=native_ref,windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--independent', type=Path, required=True)
    parser.add_argument('--control', type=Path, nargs=2, action='append', required=True,
                        metavar=('PLAN','NATIVE'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    independent_ref, independent = io.document(args.independent)
    native_ref, native = document(independent['native']['path'])
    io.require(native_ref == independent['native']
               and independent['schema'] == 'independent-awp-draw-running-audit.2000947.v1',
               'Pinned converted draw study required')
    controls = [control_result(plan, receipt, native['runtime']) for plan,receipt in args.control]
    observed = [dict(pawn=row['pawn'],**summarize(row['summary'])) for row in independent['windows']]
    io.require(io.pin(args.independent) == independent_ref, 'Independent study changed')
    result = dict(schema='independent-awp-draw-genuine-comparison.2000947.v1',producer=io.pin(__file__),
                  independent=independent_ref, native=native_ref, runtime=native['runtime'],
                  converted_windows=observed, genuine_controls=controls, settling_threshold_units=1.,
                  controls_share_draw_class_and_client=True, exact_motion_or_pose_reference=False,
                  renderer_or_lighting_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),converted=observed,
                          genuine=[w['measurement'] for run in controls for w in run['windows']])))


if __name__ == '__main__':
    main()
