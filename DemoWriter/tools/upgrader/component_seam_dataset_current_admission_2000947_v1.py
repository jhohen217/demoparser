"""Condition unchanged native seam metrics on source-sampled relative Aim.

The phase inputs must belong to the exact native observation and original
source. Current packet angles and measured bone errors never choose the bin.
This dataset alone does not admit a calibration, candidate or conversion.
"""
import bisect
from pathlib import Path

from . import component_seam_dataset_v2 as previous
from .component_seam_dataset_v2 import complete_partitions, direction
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .capture_source_roles_v3 import load as load_source_roles
from .motion_report_projection_v1 import expand as expand_motion
from .component_seam_epoch_proof_v8 import load as load_epochs
from .source_sampled_aim_v3 import scene_angles, source_relative, step
from .replay_scene_rotation_history_v4 import replay as scene_replay
from .qangle_replay_policy_v4 import prediction as eye_replay

AIM_BINS = [.1, .35, .7, 1.4, 2.8, 5.]
DEPENDENCIES = ('component_seam_dataset_v2.py', 'native_label_seam_screen_v1.py',
    'observer_time_seam_metrics_v1.py', 'component_seam_epoch_proof_v8.py',
    'audit_running_pose_components_v6.py', 'audit_running_pose_components_v9.py',
    'motion_report_projection_v1.py', 'source_sampled_aim_v3.py',
    'replay_scene_rotation_history_v4.py', 'qangle_replay_policy_v4.py',
    'audit_combined_pose_phase_v6.py', 'audit_scene_rotation_history_v6.py',
    'native_qangle_blend_2000947_v1.py', 'replay_scene_rotation_history_v3.py',
    'source_sampled_aim_2000947_v1.py', 'capture_source_roles_v3.py', 'audit_qangle_history_v10.py', 'audit_body_pose_history_v9.py')


def dependencies():
    return [io.pin(Path(__file__).with_name(name)) for name in DEPENDENCIES]


def check_dependencies(expected):
    io.require(expected == dependencies(), 'Frozen source-sampled dataset dependencies changed')


def load_audit(path, phase_path):
    ref, audit = document(path)
    root = Path(__file__).parent
    producer = 'audit_running_pose_components_v9.py' if audit['schema'] == 'running-native-component-seam-audit.v3' else 'audit_running_pose_components_v6.py'
    io.require(audit['schema'] in ('running-native-component-seam-audit.v2', 'running-native-component-seam-audit.v3') and
        audit['producer'] == io.pin(root/producer) and
        audit['source_clock_kind'] == 'exact_recipe_body_and_typed_component_identity' and
        audit['source_clock_added_offset'] == 0 and not audit.get('source_domain_filter') and
        audit['excluded_observation_frames'] == 0 and not audit['missing_source_motion_fields'],
        'Complete source/component motion audit required')
    nr, native = document(audit['observation']['path'])
    io.require(nr == audit['observation'] and native['label_boundaries'] and
        all(w['paused_end_clock_matches_console'] for w in native['running_windows']), 'Exact native boundary observation required')
    audit = expand_motion(audit, nr, native)
    bindings, proof = load_epochs(nr, native, audit['epoch_proof']['recipe_epochs']['path'],
                                 audit['epoch_proof']['component_state']['path'])
    fr, phase = document(phase_path)
    io.require(phase['schema'] == 'combined-source-body-eye-phase-audit.2000947.v4' and
        phase['producer'] == io.pin(root/'audit_combined_pose_phase_v6.py') and
        phase['sampled_aim_producer'] == io.pin(root/'source_sampled_aim_v3.py') and
        phase['source_sampled_relative_aim_checked'] and phase['original_source_scene_angles_used'] and
        phase['observation'] == nr and phase['source'] == audit['source'] and
        phase['native_bones_used_as_conditioning_values'] is False and
        all(r['direct_source_eye_bit_exact'] and r['geometry']['cache_time_matches'] for r in phase['rows']),
        'Exact same-observation original-source phase inputs required')
    _, plan = io.document(phase['plan']['path'])
    roles = load_source_roles(nr, native, plan, path)
    io.require(phase['source_roles'] == roles and roles['original_source'] == audit['source'] and
               roles['native_demo'] == audit['candidate'] and roles['source_motion_audit'] == ref,
               'Exact original-source motion parent and native candidate role proof required')
    er, eye = document(phase['eye_audit']['path'])
    sr, scene = document(phase['scene_audit']['path'])
    io.require(er == phase['eye_audit'] and sr == phase['scene_audit'] and
        eye['observation'] == scene['observation'] == nr and eye['source'] == scene['source'] == audit['source'] and
        eye['replay_check_pass'] and scene['all_modelled_rows_consistent'] and scene['source_snapshot_angles_checked'],
        'Bound source history and all-row scene checks required')
    _, profile = io.document(Path(eye['native_blend_profile']['path']))
    raw = [r for w in native['running_windows'] for r in w['rows']]
    io.require(proof == audit['epoch_proof'] and len(raw) == len(audit['rows']) == audit['accepted_frames'] == len(phase['rows']),
        'Every actual accepted sample must enter the phase dataset')
    for original, row, binding, sampled in zip(raw, audit['rows'], bindings, phase['rows']):
        io.require(all(row[k] == v for k, v in original.items()) and row['source_active_weapon_matches'] and
            row['source_active_weapon_wire_handle'] == original['active_weapon_wire_handle'] and
            row['source_body_snapshot_label'] == binding['body_packet_label'] and
            row['source_snapshot_label'] == binding['component_packet_label'] and
            sampled['label'] == original['demo_label'] and sampled['client_frame'] == original['client_frame'],
            'Original native metrics, identity and exact sample epochs required')
        h = original['graph_fields']['_observed_body_pose_history']
        sp = scene_replay(h['scene_transform_history'], h['call_argument_observation'], profile['blend_constants'])
        ep = eye_replay(h['procedural_eye'], profile['blend_constants'])
        source = scene_angles(sp, eye['source_packet_clock'], eye['source_body_angle_values'], profile['blend_constants'])
        io.require(sampled['scene_sampler'] == sp and sampled['eye_sampler'] == ep and sampled['source_scene_sample'] == source and
            sampled['body_sampled_source_angles'] == source['angles'] and sampled['eye_sampled_source_angles'] == ep['predicted_angles'] and
            sampled['source_sampled_relative_aim'] == source_relative(ep['predicted_angles'], source['angles']) and
            sampled['observed_time'] == original['graph_fields']['_observation_clock']['before']['time_candidate'],
            'Every source-derived phase value must cold-recompute without a bone input')
    io.require(pin_demo(audit['source']['path']) == audit['source'] and
               pin_demo(audit['candidate']['path']) == audit['candidate'], 'Audited DEM changed')
    return ref, dict(audit, source_phase_proof=fr, source_phase_rows=phase['rows']), native


def measured_rows(audit, eligibility, starts, policy):
    io.require(eligibility.get('eye_step_bins') is None and eligibility['relative_aim_step_bins'] == AIM_BINS and
               eligibility['aim_step_clock'] == 'observed_source_samplers', 'Predeclared actual source sampler conditioning required')
    rules = {k: v for k, v in eligibility.items() if k not in ('relative_aim_step_bins', 'aim_step_clock')}
    source = {}
    for row in audit['source_phase_rows']:
        source.setdefault(row['label'], row)
    result = []
    for row in previous.measured_rows(audit, rules, starts, policy):
        value = dict(row)
        if value['group'] is not None:
            sampled = step(source[row['previous_demo_label']], source[row['demo_label']])
            io.require(sampled['elapsed_global_seconds'] == value['observer_time']['elapsed_global_seconds'],
                       'Source inputs and native metrics must share the same observed interval')
            index = bisect.bisect_left(AIM_BINS, sampled['direction_step_degrees_per_observer_tick'])
            value['source_sampled_relative_aim_step'] = sampled
            value['group'] += '|sampled_relative_aim_step:' + str(index)
        result.append(value)
    return result
