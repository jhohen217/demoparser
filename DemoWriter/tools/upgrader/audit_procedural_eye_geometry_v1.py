"""Audit cached procedural eye inputs without fitting a packet or bone lag.

The geometric prediction anchors to observed head/root bones, so it diagnoses
the helper's procedural input only. It does not qualify source body poses.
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
from .audit_running_pose_components_v3 import resident_path, motion_value
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire


def angle_difference(a, b):
    return [(x-y+180.) % 360.-180. for x, y in zip(a, b)]


def compare_angles(native, source):
    io.require(len(native) == len(source) == 3 and all(math.isfinite(x) for x in native+source),
               'Complete finite source/native eye angles required')
    return dict(native_direct_angles=native, source_angles=source,
                f32_bit_exact=struct.pack('<3f', *native) == struct.pack('<3f', *source),
                wrapped_difference=angle_difference(native, source))


def boundary_diagnostics(window):
    result = []
    previous = None
    for row in window['rows']:
        if previous is not None and row['demo_label'] == previous['demo_label']:
            continue
        eye = row['graph_fields']['_observed_runtime_tasks']['procedural_eye']
        if previous is not None and 'predicted_root_relative_target' in eye:
            old = previous['graph_fields']['_observed_runtime_tasks']['procedural_eye']
            if 'predicted_root_relative_target' in old:
                predicted = math.dist(old['predicted_root_relative_target'], eye['predicted_root_relative_target'])
                actual = math.dist(old['observed_root_relative_target'], eye['observed_root_relative_target'])
                result.append(dict(previous_demo_label=previous['demo_label'], demo_label=row['demo_label'],
                                   predicted_helper_step=predicted, observed_helper_step=actual,
                                   absolute_step_error=abs(predicted-actual), raw_metrics=row.get('label_boundary')))
        previous = row
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--recipe-epochs', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    nr, native = document(args.observation)
    er, epochs = document(args.recipe_epochs)
    io.require(native['state'] == 'observations_collected' and native['process_exit_code'] == 0 and not native['failures'] and
               all(native[k] for k in ('owned_process_closed', 'source_unchanged', 'runtime_unchanged',
               'adapter_sources_unchanged', 'alias_removed', 'fps_limit_controls_restored', 'demo_prediction_control_restored')),
               'Successful restored owned observation required')
    io.require(epochs['observation'] == nr and epochs['accepted_frames'] == epochs['unambiguous_resident_identity_frames'],
               'Every source recipe must match uniquely')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase audit required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    source = native['demo']
    io.require(pin_demo(source['path']) == source, 'Unchanged source required')
    rows = [r for w in native['running_windows'] for r in w['rows']]
    io.require(rows and len(rows) == len(epochs['rows']), 'Complete unfiltered observation rows required')
    labels = sorted({e['matched_packet_labels'][0] for e in epochs['rows']})
    pawn, handle = epochs['source_pawn'], epochs['source_wire_handle']
    data = Path(source['path']).read_bytes()
    cid = class_id(data, 'CCSPlayerPawn')
    checkpoints = {f[2] for f in wire.frames(data) if f[1] & ~64 == 13}
    tools = Toolset()
    queries_retired = []
    def query(t, paths):
        return dict(tick=t, entity_id=pawn, serial=handle >> 14, class_id=cid, field_paths=paths)
    def fields(queries, phase):
        path = args.out.with_suffix('.'+phase+'.temporary.json')
        try:
            with path.open('x', encoding='utf8', newline='') as stream:
                json.dump(dict(queries=queries), stream)
            raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), source['path'], str(path)], timeout=120)
            io.require(len(raw) <= 16*1024**2, 'Bounded source eye field export required')
            result, duplicates = reconcile(json.loads(raw), checkpoints)
            queries_retired.append(dict(file=io.pin(path), queries=queries, duplicate_reconciliation=duplicates))
            return result
        finally:
            if path.exists():
                io.ordinary_path(path, (io.SCRATCH,))
                subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                                'Remove-Item -LiteralPath $env:PROCEDURAL_EYE_QUERY -ErrorAction Stop'],
                               env={**os.environ, 'PROCEDURAL_EYE_QUERY': str(path)}, check=True, capture_output=True)
    seed = fields([query(labels[0], [])], 'seed')
    eye_path = resident_path(seed, 'm_angEyeAngles')
    exported = fields([query(t, [eye_path]) for t in labels], 'eyes')
    values = {}
    for r in exported:
        io.require(r['entity_id'] == pawn and r['serial'] == handle >> 14 and r['tick'] in labels and
                   r['field_path'] == eye_path and r['tick'] not in values, 'One exact source eye field per packet required')
        values[r['tick']] = motion_value('m_angEyeAngles', r['value'])
    io.require(set(values) == set(labels), 'Every current source eye input required')
    result_rows = []
    for row, epoch in zip(rows, epochs['rows']):
        io.require(row['demo_label'] == epoch['demo_label'] and row['client_tick'] == epoch['client_tick'] and
                   len(epoch['matched_packet_labels']) == 1, 'Exact same-observation recipe binding required')
        label, = epoch['matched_packet_labels']
        eye = row['graph_fields']['_observed_runtime_tasks']['procedural_eye']
        result_rows.append(dict(demo_label=row['demo_label'], packet_label=label, client_tick=row['client_tick'],
                                source_comparison=compare_angles(eye['direct_network_angles'], values[label]),
                                procedural_input=eye))
    boundaries = [b for w in native['running_windows'] for b in boundary_diagnostics(w)]
    errors = sorted(r['procedural_input']['geometry']['position_error'] for r in result_rows)
    summary = dict(samples=len(result_rows), exact_direct_source_inputs=sum(r['source_comparison']['f32_bit_exact'] for r in result_rows),
                   max_direct_source_wrapped_error=max(abs(x) for r in result_rows for x in r['source_comparison']['wrapped_difference']),
                   cache_time_matches=sum(r['procedural_input']['selected_cache_time_matches_requested'] for r in result_rows),
                   geometry_error_median=errors[len(errors)//2], geometry_error_p95=errors[math.ceil(len(errors)*.95)-1],
                   geometry_error_max=max(errors), boundaries=len(boundaries),
                   boundary_step_error_max=max((b['absolute_step_error'] for b in boundaries), default=None))
    tools.check_unchanged()
    io.require(io.pin(args.observation) == nr and io.pin(args.recipe_epochs) == er and pin_demo(source['path']) == source,
               'Procedural eye audit inputs changed')
    result = dict(schema='native-procedural-eye-geometry-audit.v1', producer=io.pin(__file__), observation=nr,
                  recipe_epochs=er, source=source, tools=tools.receipt(), source_eye_path=eye_path,
                  retired_queries=queries_retired, summary=summary, rows=result_rows, boundaries=boundaries,
                  original_failures_or_metrics_modified=False, offset_applied=False, thresholds_changed=False,
                  head_and_root_anchors_are_observed=True, source_pose_accuracy_qualified=False,
                  full_presentation_phase_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
