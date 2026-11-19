"""Match native history ticks/values to DEM packets and replay bounded blends.

Interpolation uses observed native delay and its bypass argument. No source
tick shift is chosen. Outside-history cases remain explicitly unmodelled.
"""
import argparse
import collections
import json
import math
import os
from pathlib import Path
import struct
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .capture_source_roles_v1 import load as load_source_roles, require_clock_correspondence
from .current_toolset_v1 import Toolset
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_components_v3 import resident_path, motion_value, packet_server_clock
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire
from .native_qangle_blend_2000946_v1 import blend, f32
from .current_capture_2000939.readonly_qangle_history_2000946_v1 import layout


from .qangle_replay_policy_v3 import prediction


def select_history_clock(complete_clock, indexed_labels, history_ticks):
    selected = set(indexed_labels)
    return {tick: label for tick, label in complete_clock.items() if label in selected or tick in history_ticks}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--recipe-epochs', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--design', type=Path, required=True)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--source-motion-audit', type=Path)
    args = p.parse_args(argv)
    dr, design = io.document(args.design)
    io.require(design['policy'] == io.pin(Path(prediction.__code__.co_filename)), 'Frozen replay policy required')
    nr, native = document(args.observation)
    capture_plan_ref, capture_plan = io.document(args.plan)
    source_roles = load_source_roles(nr, native, capture_plan, args.source_motion_audit)
    er, epochs = document(args.recipe_epochs)
    io.require(native['state'] == 'observations_collected' and not native['failures'] and native['process_exit_code'] == 0 and
               all(native[k] for k in ('owned_process_closed', 'source_unchanged', 'runtime_unchanged',
               'adapter_sources_unchanged', 'alias_removed', 'fps_limit_controls_restored', 'demo_prediction_control_restored')),
               'Successful closed restored history capture required')
    io.require(epochs['observation'] == nr and epochs['accepted_frames'] == epochs['unambiguous_resident_identity_frames'],
               'Complete exact same-observation resident recipe evidence required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase history audit required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    rows = [r for w in native['running_windows'] for r in w['rows']]
    io.require(rows and len(rows) == len(epochs['rows']), 'Complete unfiltered native row set required')
    source = source_roles['original_source']
    io.require(pin_demo(source['path']) == source, 'Original source unchanged required')
    data = Path(source['path']).read_bytes()
    all_labels = sorted({f[2] for f in wire.frames(data) if f[1] & ~64 in (7,13) and f[2] >= 2})
    complete_clock = packet_server_clock(data, all_labels)
    body_ticks = {point['tick'] for row in rows for context in row['graph_fields']['_observed_body_pose_history']['histories']
                  for point in context['entries'][:2]}
    scene_ticks = {point['tick'] for row in rows for context in row['graph_fields']['_observed_body_pose_history']['scene_transform_history']['histories'] for point in context['entries']}
    history_ticks = scene_ticks | body_ticks | {point['tick'] for row in rows
        for point in row['graph_fields']['_observed_body_pose_history']['procedural_eye']['history']['entries']}
    io.require(history_ticks <= complete_clock.keys(), 'Every retained history tick must exist in the original source')
    clock = select_history_clock(complete_clock, epochs['indexed_packet_labels'], history_ticks)
    native_data = Path(native['demo']['path']).read_bytes()
    native_labels = sorted({f[2] for f in wire.frames(native_data) if f[1] & ~64 in (7,13) and f[2] >= 2})
    native_clock = packet_server_clock(native_data, native_labels)
    require_clock_correspondence(clock, native_clock)
    checkpoints = {f[2] for f in wire.frames(data) if f[1] & ~64 == 13}
    labels = sorted(set(clock.values()))
    tools = Toolset()
    pawn, serial = epochs['source_pawn'], epochs['source_wire_handle'] >> 14
    cid = class_id(data, 'CCSPlayerPawn')
    retired = []
    def query(t, paths):
        return dict(tick=t, entity_id=pawn, serial=serial, class_id=cid, field_paths=paths)
    def fields(queries, phase):
        path = args.out.with_suffix('.'+phase+'.temporary.json')
        try:
            with path.open('x', encoding='utf8', newline='') as stream:
                json.dump(dict(queries=queries), stream)
            raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), source['path'], str(path)], timeout=120)
            io.require(len(raw) <= 16*1024**2, 'Bounded source angle catalog required')
            result, duplicates = reconcile(json.loads(raw), checkpoints)
            retired.append(dict(file=io.pin(path), queries=queries, reconciliation=duplicates))
            return result
        finally:
            if path.exists():
                io.ordinary_path(path, (io.SCRATCH,))
                subprocess.run(['powershell.exe', '-NoProfile', '-Command', 'Remove-Item -LiteralPath $env:QANGLE_HISTORY_QUERY -ErrorAction Stop'],
                               env={**os.environ, 'QANGLE_HISTORY_QUERY': str(path)}, check=True, capture_output=True)
    seed = fields([query(labels[0], [])], 'seed')
    path = resident_path(seed, 'm_angEyeAngles')
    body_path = resident_path(seed, 'm_angRotation')
    exported = fields([query(t, [path, body_path]) for t in labels], 'angles')
    values, body_values = {}, {}
    for r in exported:
        io.require(r['entity_id'] == pawn and r['serial'] == serial and r['tick'] in labels and
                   r['field_path'] in (path, body_path), 'Declared source angle fields required')
        selected, name = (values, 'm_angEyeAngles') if r['field_path'] == path else (body_values, 'm_angRotation')
        io.require(r['tick'] not in selected, 'Unique indexed source angle value required')
        selected[r['tick']] = motion_value(name, r['value'])
    io.require(set(values) == set(body_values) == set(labels), 'Complete indexed eye and body-angle catalogs required')
    pr, profile = io.document(Path(__file__).parent/'profiles/qangle_history_2000946_v4.json')
    io.require(pr['sha256'] == 'A50AB62694FC917FB8738C4B6CF93E54F1B03B477FD6A89F26F93183BCAFF626', 'Frozen native blend constants required')
    io.require(pr == design['native_profile'] and io.pin(Path(blend.__code__.co_filename)) == design['blend_model'], 'Exact design binary/blend bindings required')
    result_rows = []
    for row, epoch in zip(rows, epochs['rows']):
        io.require(row['demo_label'] == epoch['demo_label'] and row['client_tick'] == epoch['client_tick'], 'Exact history/recipe row pairing required')
        eye = row['graph_fields']['_observed_body_pose_history']['procedural_eye']
        history = eye['history']
        io.require(layout(bytes.fromhex(history['header_hex'])) == history['layout'], 'Retained ring header must reparse exactly')
        matches = []
        for point in history['entries']:
            tick, slot = struct.unpack_from('<ih', bytes.fromhex(point['record_hex']))
            angles = list(struct.unpack('<3f', bytes.fromhex(point['value_hex'])))
            io.require(tick == point['tick'] and slot == point['value_slot'] and angles == point['angles'] and
                       point['seconds'] == tick/64, 'Exact retained active history record required')
            label = clock.get(tick)
            exact = label is not None and bytes.fromhex(point['value_hex']) == struct.pack('<3f', *values[label])
            matches.append(dict(history_tick=tick, packet_label=label, f32_bit_exact=exact, native_angles=angles,
                                source_angles=values.get(label), source_tick_offset=0))
        result_rows.append(dict(demo_label=row['demo_label'], client_tick=row['client_tick'],
                                history=history, source_matches=matches, prediction=prediction(eye, profile['blend_constants'])))
    points = [m for r in result_rows for m in r['source_matches']]
    predicted = [r['prediction'] for r in result_rows]
    errors = [p['maximum_angle_error'] for p in predicted if 'maximum_angle_error' in p]
    unsupported = sum(p['classification'] not in ('native_delay_bracketed_blend','native_after_newest_hold') for p in predicted)
    summary = dict(unmodelled_rows=unsupported, cache_time_matches=sum(r['graph_fields']['_observed_body_pose_history']['procedural_eye']['selected_cache_time_matches_requested'] for r in rows), rows=len(result_rows), history_points=len(points), source_tick_value_exact=sum(m['f32_bit_exact'] for m in points),
                   missing_source_tick=sum(m['packet_label'] is None for m in points), source_mismatches=sum(not m['f32_bit_exact'] for m in points),
                   prediction_classifications=dict(collections.Counter(p['classification'] for p in predicted)),
                   maximum_supported_angle_error=max(errors, default=None),
                   outside_history_cached_equals_newest=sum(p.get('cached_equals_newest', False) for p in predicted))
    tools.check_unchanged()
    io.require(io.pin(args.observation) == nr and io.pin(args.recipe_epochs) == er and pin_demo(source['path']) == source, 'History audit inputs changed')
    result = dict(schema='native-qangle-history-audit.v8', producer=io.pin(__file__), observation=nr, recipe_epochs=er, source=source, native_demo=native['demo'],
                  capture_plan=capture_plan_ref, source_roles=source_roles, original_native_history_clocks_match=True,
                  source_clock_selection='explicit indexed recipe packets plus all actual scene-transform, body and eye history ticks; no radius or offset fit',
                  source_packet_clock=clock, source_angle_values=values, source_angle_path=path, source_body_angle_values=body_values, source_body_angle_path=body_path, tools=tools.receipt(),
                  design=dr, replay_policy=io.pin(Path(prediction.__code__.co_filename)),
                  replay_check_pass=(unsupported == 0 and all(m['f32_bit_exact'] for m in points) and len(errors)==len(rows) and
                    max(errors,default=float('inf')) <= design['maximum_angle_error_degrees'] and
                    all(r['graph_fields']['_observed_body_pose_history']['procedural_eye']['selected_cache_time_matches_requested'] for r in rows)),
                  native_blend_profile=pr, blend_model=io.pin(Path(blend.__code__.co_filename)),
                  ring_parser=io.pin(Path(layout.__code__.co_filename)), retired_queries=retired, rows=result_rows, summary=summary,
                  source_label_offset_fitted=False, thresholds_changed=False, unobserved_native_branches_qualified=False,
                  bit_exact_native_trig_reproduced=False, full_presentation_phase_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
