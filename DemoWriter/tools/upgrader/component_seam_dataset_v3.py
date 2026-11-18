"""Condition unchanged native seam metrics on recorded relative eye/body Aim.

Absolute eye motion alone cannot bound Aim when the body turns. This successor
retains the previous branch/provenance/clock proofs and all measured metrics.
It changes only the source input used for conditioning; no sample is shifted.
"""
import bisect
import math
from pathlib import Path

from . import component_seam_dataset_v2 as previous
from .component_seam_dataset_v2 import complete_partitions, direction
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .component_seam_epoch_proof_v3 import load as load_epochs_v3
from .component_seam_epoch_proof_v4 import load as load_epochs_v4
from .current_capture_2000938 import destination_dockcase_v1 as io
from .source_aim_values_v1 import source_angles


DEPENDENCIES = ('component_seam_dataset_v2.py', 'native_label_seam_screen_v1.py',
                'observer_time_seam_metrics_v1.py', 'source_aim_values_v1.py',
                'component_seam_epoch_proof_v3.py', 'component_seam_epoch_proof_v4.py',
                'audit_running_pose_components_v3.py', 'audit_running_pose_components_v4.py',
                'capture_equivalence_2000946_v1.py')
AIM_BINS = [.1, .35, .7, 1.4, 2.8, 5.]


def load_audit(path):
    ref, audit = document(path)
    io.require(audit['schema'] == 'running-native-component-seam-audit.v2'
               and audit['producer'] in [io.pin(Path(__file__).with_name(n))for n in
                   ('audit_running_pose_components_v3.py','audit_running_pose_components_v4.py')]
               and audit['source_clock_kind'] == 'exact_recipe_body_and_typed_component_identity'
               and audit['source_clock_added_offset'] == 0
               and not audit.get('source_domain_filter') and audit['excluded_observation_frames'] == 0
               and not audit['missing_source_motion_fields'], 'Complete current component seam audit required')
    nr, native = document(audit['observation']['path'])
    io.require(nr == audit['observation'] and native['label_boundaries']
               and all(w['paused_end_clock_matches_console'] for w in native['running_windows']),
               'Exact native boundary observation required')
    loaders={io.pin(Path(__file__).with_name('component_seam_epoch_proof_v3.py'))['sha256']:load_epochs_v3,
             io.pin(Path(__file__).with_name('component_seam_epoch_proof_v4.py'))['sha256']:load_epochs_v4}
    load_epochs=loaders.get(audit['epoch_proof']['producer']['sha256'])
    io.require(load_epochs is not None,'Qualified component epoch proof producer required')
    bindings, proof = load_epochs(nr, native, audit['epoch_proof']['recipe_epochs']['path'],
                                 audit['epoch_proof']['component_state']['path'])
    raw = [r for w in native['running_windows'] for r in w['rows']]
    io.require(proof == audit['epoch_proof'] and len(raw) == len(audit['rows']) == audit['accepted_frames'],
               'Every actual accepted native sample required')
    for original, row, binding in zip(raw, audit['rows'], bindings):
        io.require(all(row[k] == v for k, v in original.items())
                   and row['source_active_weapon_matches']
                   and row['source_active_weapon_wire_handle'] == original['active_weapon_wire_handle']
                   and row['source_body_snapshot_label'] == binding['body_packet_label']
                   and row['source_snapshot_label'] == binding['component_packet_label'],
                   'Original native metrics and exact source epochs must be retained')
    io.require(pin_demo(audit['source']['path']) == audit['source']
               and pin_demo(audit['candidate']['path']) == audit['candidate'], 'Audited DEM changed')
    return ref, audit, native


def dependencies():
    return [io.pin(Path(__file__).with_name(name)) for name in DEPENDENCIES]


def check_dependencies(expected):
    io.require(expected == dependencies(), 'Frozen source-Aim dataset dependencies changed')


def relative_aim_step(before, after):
    io.require(after['source_body_snapshot_label'] == before['source_body_snapshot_label']+1,
               'Source Aim inputs require consecutive recorded recipe packets')
    elapsed = after['source_kinematics']['elapsed_server_ticks']
    io.require(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed > 0,
               'Positive actual source packet interval required')
    values = []
    for row in (before, after):
        motion = row['source_motion']
        values.append(source_angles(motion['m_angEyeAngles'], motion['m_angRotation']))
    vectors = []
    for value in values:
        yaw, pitch = math.radians(value['yaw']), math.radians(value['pitch'])
        vectors.append((math.cos(pitch)*math.cos(yaw), math.cos(pitch)*math.sin(yaw), -math.sin(pitch)))
    a, b = vectors
    cross = (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
    angle = math.degrees(math.atan2(math.sqrt(sum(v*v for v in cross)), sum(x*y for x, y in zip(a, b))))
    return dict(previous_source_packet_label=before['source_body_snapshot_label'],
                source_packet_label=after['source_body_snapshot_label'],
                elapsed_source_server_ticks=elapsed,
                previous_relative_angles=values[0], relative_angles=values[1],
                direction_step_degrees=angle,
                direction_step_degrees_per_server_tick=angle/elapsed,
                source_clock_added_offset=0)


def measured_rows(audit, eligibility, starts, policy):
    io.require(eligibility.get('eye_step_bins') is None
               and eligibility['relative_aim_step_bins'] == AIM_BINS
               and eligibility['aim_step_clock'] == 'source_packet_origins',
               'Explicit predeclared relative-Aim source conditioning required')
    # The original eye-angle jump refusal and every other eligibility rule stay
    # active. Only the old eye-step grouping is replaced by the causal input.
    rules = {k: v for k, v in eligibility.items()
             if k not in ('relative_aim_step_bins', 'aim_step_clock')}
    first = {}
    for row in audit['rows']:
        first.setdefault(row['demo_label'], row)
    rows = previous.measured_rows(audit, rules, starts, policy)
    result = []
    for row in rows:
        value = dict(row)
        if value['group'] is not None:
            before, after = first[row['previous_demo_label']], first[row['demo_label']]
            step = relative_aim_step(before, after)
            value['source_relative_aim_step'] = step
            value['source_absolute_eye_step_per_server_tick'] = row['source_kinematics']['eye_angle_max_step_per_server_tick']
            index = bisect.bisect_left(AIM_BINS, step['direction_step_degrees_per_server_tick'])
            value['group'] += '|relative_aim_step:' + str(index)
        result.append(value)
    return result
