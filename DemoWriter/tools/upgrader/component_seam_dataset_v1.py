"""Load complete seam data with explicit body and live-component provenance."""
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .component_seam_epoch_proof_v1 import load as load_epochs_v1
from .component_seam_epoch_proof_v2 import load as load_epochs_v2
from .native_label_seam_screen_v1 import boundary_rows
from .observer_time_seam_metrics_v1 import measure


def load_audit(path):
    ref, audit = document(path)
    io.require(audit['schema'] == 'running-native-component-seam-audit.v1'
               and audit['producer'] in [io.pin(Path(__file__).with_name(n))for n in
                   ('audit_running_pose_components_v1.py','audit_running_pose_components_v2.py')]
               and audit['source_clock_kind'] == 'exact_recipe_body_and_typed_component_identity'
               and audit['source_clock_added_offset'] == 0
               and not audit.get('source_domain_filter') and audit['excluded_observation_frames'] == 0
               and not audit['missing_source_motion_fields'], 'Complete current component seam audit required')
    nr, native = document(audit['observation']['path'])
    io.require(nr == audit['observation'] and native['label_boundaries']
               and all(w['paused_end_clock_matches_console'] for w in native['running_windows']),
               'Exact native boundary observation required')
    loaders={io.pin(Path(__file__).with_name('component_seam_epoch_proof_v1.py'))['sha256']:load_epochs_v1,
             io.pin(Path(__file__).with_name('component_seam_epoch_proof_v2.py'))['sha256']:load_epochs_v2}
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


def direction(row):
    motion = row['source_kinematics']
    speed = motion['planar_step_per_server_tick']
    io.require(type(speed) in (int, float) and math.isfinite(speed) and speed >= 0,
               'Finite recorded planar motion required')
    if speed <= .01:
        return 'stationary'
    angle = motion['movement_relative_body_degrees']
    io.require(type(angle) in (int, float) and math.isfinite(angle) and -180 <= angle <= 180,
               'Recorded movement relative to body yaw required')
    if -45 <= angle < 45:
        return 'forward'
    if 45 <= angle < 135:
        return 'left'
    if -135 <= angle < -45:
        return 'right'
    return 'backward'


def measured_rows(audit, eligibility, starts, policy):
    io.require(eligibility['movement_clock'] == 'source_packet_origins'
               and eligibility['motion_direction_sectors'] is True,
               'Explicit recorded body-motion direction conditioning required')
    io.require(policy['seconds_per_nominal_tick'] == audit['epoch_proof']['declared_server_interval'],
               'Observer rate units must use the actual declared server interval')
    first = {}
    for row in audit['rows']:
        first.setdefault(row['demo_label'], row)
    output = []
    for row in boundary_rows(audit, eligibility, starts):
        value = dict(row)
        if row['group'] is not None:
            previous, current = first[row['previous_demo_label']], first[row['demo_label']]
            before, after = direction(previous), direction(current)
            # Sector boundaries are continuous motion, not exclusions. Keep
            # their metrics and classify by the current recorded direction.
            value['movement_direction_transition'] = before != after
            value['group'] += '|direction:' + after
            value['observer_time'] = measure(previous, current, policy)
            if not value['observer_time']['eligible']:
                value['group'], value['exclusion'] = None, 'observer_clock_interval'
        output.append(value)
    return output


def complete_partitions(natives):
    """A calibration must include every window of each partitioned parent."""
    seen = {}
    for native in natives:
        projection = native.get('observation_projection')
        if projection is None:
            continue
        entry = seen.setdefault(projection['manifest_path'], [])
        entry.extend(projection['indices'])
    for path, indices in seen.items():
        _, manifest = io.document(path)
        io.require(sorted(indices) == list(range(len(manifest['windows']))),
                   'Every partitioned native window must enter calibration exactly once')
