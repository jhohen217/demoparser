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
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_components_v3 import resident_path, motion_value, packet_server_clock
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire
from .native_qangle_blend_2000946_v1 import blend, f32
from .current_capture_2000939.readonly_qangle_history_2000946_v1 import layout


def prediction(eye, constants):
    history = eye['history']
    if 'delay_bypassed' not in history:
        return dict(classification='delay_bypass_not_observed')
    target = f32(eye['requested_time']-(0 if history['delay_bypassed'] else history['layout']['delay_seconds']))
    points = history['entries']
    pairs = [(new, old) for new, old in zip(points, points[1:])
             if old['seconds'] <= target <= new['seconds'] and old['tick'] < new['tick']]
    if not pairs:
        return dict(classification='outside_bracketed_history', effective_time=target,
                    cached_equals_newest=bool(points) and eye['selected_angles'] == points[0]['angles'])
    new, old = pairs[0]
    alpha = f32(f32(target-old['seconds'])/f32(new['seconds']-old['seconds']))
    expected = blend(old['angles'], new['angles'], alpha, constants)
    errors = [abs((a-b+180) % 360-180) for a, b in zip(expected, eye['selected_angles'])]
    return dict(classification='native_delay_bracketed_blend', effective_time=target,
                older_tick=old['tick'], newer_tick=new['tick'], fraction=alpha, predicted_angles=expected,
                observed_angles=eye['selected_angles'], maximum_angle_error=max(errors))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--recipe-epochs', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    nr, native = document(args.observation)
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
    source = native['demo']
    io.require(pin_demo(source['path']) == source, 'Original source unchanged required')
    data = Path(source['path']).read_bytes()
    clock = packet_server_clock(data, epochs['indexed_packet_labels'])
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
    path = resident_path(fields([query(labels[0], [])], 'seed'), 'm_angEyeAngles')
    exported = fields([query(t, [path]) for t in labels], 'eyes')
    values = {}
    for r in exported:
        io.require(r['entity_id'] == pawn and r['serial'] == serial and r['tick'] in labels and
                   r['field_path'] == path and r['tick'] not in values, 'Unique declared source angle field required')
        values[r['tick']] = motion_value('m_angEyeAngles', r['value'])
    io.require(set(values) == set(labels), 'Complete indexed source angle catalog required')
    pr, profile = io.document(Path(__file__).parent/'profiles/qangle_history_2000946_v2.json')
    io.require(pr['sha256'] == '9CC82CA458C6EFCC108997907490B398FD46FB696BBE58BE88DBA74D83281173', 'Frozen native blend constants required')
    result_rows = []
    for row, epoch in zip(rows, epochs['rows']):
        io.require(row['demo_label'] == epoch['demo_label'] and row['client_tick'] == epoch['client_tick'], 'Exact history/recipe row pairing required')
        eye = row['graph_fields']['_observed_runtime_tasks']['procedural_eye']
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
    summary = dict(rows=len(result_rows), history_points=len(points), source_tick_value_exact=sum(m['f32_bit_exact'] for m in points),
                   missing_source_tick=sum(m['packet_label'] is None for m in points), source_mismatches=sum(not m['f32_bit_exact'] for m in points),
                   prediction_classifications=dict(collections.Counter(p['classification'] for p in predicted)),
                   maximum_bracketed_angle_error=max(errors, default=None),
                   outside_history_cached_equals_newest=sum(p.get('cached_equals_newest', False) for p in predicted))
    tools.check_unchanged()
    io.require(io.pin(args.observation) == nr and io.pin(args.recipe_epochs) == er and pin_demo(source['path']) == source, 'History audit inputs changed')
    result = dict(schema='native-qangle-history-audit.v1', producer=io.pin(__file__), observation=nr, recipe_epochs=er, source=source,
                  source_packet_clock=clock, source_angle_values=values, source_angle_path=path, tools=tools.receipt(),
                  native_blend_profile=pr, blend_model=io.pin(Path(blend.__code__.co_filename)),
                  ring_parser=io.pin(Path(layout.__code__.co_filename)), retired_queries=retired, rows=result_rows, summary=summary,
                  source_label_offset_fitted=False, thresholds_changed=False, outside_history_policy_qualified=False,
                  bit_exact_native_trig_reproduced=False, full_presentation_phase_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
