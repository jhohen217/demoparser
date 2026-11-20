"""Compare the same draw-clock intervention with demo prediction on and off."""

import argparse
import csv
import json
from pathlib import Path

from .audit_locomotion_bank_transitions_v1 import payload_bytes
from .build_stock_recipe_version_ab_v1 import FIRST, RESTORE, project
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_stock_recipe_version_ab_v1 import compare, measure


def paused_state(path, demo, mode, study):
    ref, receipt = document(path)
    io.require(receipt['demo'] == demo and receipt['state'] == 'observations_collected' and
               not receipt['failures'] and receipt['demo_prediction_control']['actual'] == mode and
               receipt['process_exit_code'] == receipt['frames_saved'] == 0 and
               all(receipt[key] for key in ('owned_process_closed', 'source_unchanged', 'runtime_unchanged',
                   'task_wire_state_source_unchanged', 'demo_prediction_control_restored', 'alias_removed')),
               'Owned, restored wire capture required')
    sample, = (s for s in receipt['samples'] if s['requested_tick'] == FIRST + 1)
    bracket = [sample[f'demo_player_{side}']['normalized_tick_readonly_candidate'] for side in ('before', 'after')]
    io.require(sample['actual_paused_console_label'] == bracket[0] == FIRST + 1 and
               bracket[0] <= bracket[1] <= bracket[0] + mode and sample['observer_target_bracketed'],
               'Bounded diagnostic playhead and observed target required')
    actor, = sample['actors']
    context = actor['task_serialization_context']
    wire = actor['task_wire_state']
    active = context['active_tasks']
    io.require(actor['source_wire_handle'] == study['pawn_wire_handle'] and active['two_pass_equal'] and
               wire['two_pass_equal'] and wire['vector_data_read'] and active['pawn_predictable'] == mode,
               'Exact pawn and prediction branch required')
    return dict(native=ref, playhead_bracket=bracket, console_label_stable=sample['console_label_stable'],
                demo_context=context['demo_context_value'], game_context=context['game_context_value'],
                active_tasks=active, native_payload=wire['candidate_dynamic_data_hex'])


def verify_draw_payload(state, expected, mode):
    labels = [tick for tick, payload in expected.items() if state['native_payload'] == payload.hex()]
    lo, hi = state['playhead_bracket']
    io.require(len(labels) == 1 and lo <= labels[0] <= hi,
               'Exact edited recipe bytes must match the diagnostic playhead interval')
    draw, = (t for t in state['active_tasks']['tasks'] if t.get('resource_indices') == [581])
    io.require((draw['phase'] == 0) == (mode == 0), 'Decoded draw clock does not match the prediction branch')
    return dict(state, matching_wire_label=labels[0], decoded_draw=draw)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('study', 'stock-on', 'draw-on', 'stock-off', 'draw-off', 'draw-on-wire', 'draw-off-wire', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    study_ref, study = document(args.study)
    probe = study['probes']['65539-draw']
    io.require(probe['draw_phase_override'] == 0 and probe['checks']['envelope'] == [5, 2199],
               'Exact bounded AWP draw clock intervention required')
    with args.study.with_name('pose.csv').open(newline='', encoding='utf8') as stream:
        expected = {int(r['tick']): project(bytes.fromhex(r['topology_hex']), payload_bytes(r),
                                          study['stock_context'], 65539, draw_control=True)[0]
                    for r in csv.DictReader(stream) if FIRST <= int(r['tick']) < RESTORE}
    summary = dict(study=study_ref, producer=io.pin(__file__), comparisons={}, frames_saved=0)
    for mode, stock, draw in ((1, args.stock_on, args.draw_on), (0, args.stock_off, args.draw_off)):
        stock_ref, base, _ = measure(stock, study['source'], study, 65539, prediction=mode)
        draw_ref, edited, _ = measure(draw, probe['candidate'], study, 65539, prediction=mode)
        rows = compare(base, edited)
        io.require(all(row['named_joint_errors'] for row in rows), 'Named full-body measurements required')
        peak = max((error, row['tick'], joint) for row in rows for joint, error in row['named_joint_errors'].items())
        path = args.draw_on_wire if mode else args.draw_off_wire
        draw_pause = verify_draw_payload(paused_state(path, probe['candidate'], mode, study), expected, mode)
        summary['comparisons'][mode] = dict(stock=stock_ref, draw=draw_ref, rows=rows,
            draw_pause=draw_pause, max_named_joint_error=peak,
            max_world_root_error=max(max(row['root_errors']) for row in rows))
        if mode == 0:
            summary['comparisons'][mode]['stock_pause'] = paused_state(args.stock_off, study['source'], mode, study)
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as file:
        json.dump(summary, file, indent=2, allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()
