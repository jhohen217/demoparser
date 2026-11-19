"""Bind native observation and original DEM as separate immutable inputs.

A converted DEM never supplies its own reference angle values. Its original
source must come from the capture's pinned roster and complete typed motion
proof. All history-clock correspondence is checked separately by the caller.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .component_seam_epoch_proof_v6 import load as load_epochs
from .motion_report_projection_v1 import expand as expand_motion

GENUINE = 'owned-readonly-genuine-control-playback.2000946.v1'
CANDIDATE = 'owned-readonly-r22-poses.2000946.v1'


def select(native, roster, plan, motion=None):
    actual = native['demo']
    io.require(plan['source'] == actual, 'Plan must pin the actually played native DEM')
    if native['schema'] == GENUINE:
        io.require(native.get('recording_provenance', {}).get('kind') == 'genuine' and
                   roster['recorded_demo'] == actual, 'Genuine native recording and roster must agree')
        original, role = actual, 'genuine_reference'
        io.require(plan.get('original_source', actual) == actual, 'Genuine reference cannot substitute another source')
    else:
        io.require(native['schema'] == CANDIDATE and motion is not None,
                   'Converted playback requires its complete original-source motion proof')
        original, role = roster['source'], 'converted_candidate'
        io.require((original['bytes'], original['sha256']) != (actual['bytes'], actual['sha256']) and
                   plan.get('original_source') == original,
                   'Candidate original source must match its immutable capture roster and plan')
    if motion is not None:
        io.require(motion['source'] == original and motion['candidate'] == actual,
                   'Original reference and native candidate roles must match the typed motion proof')
    return dict(role=role, native_demo=actual, original_source=original)


def validate_motion_rows(native_ref, native, motion, bindings):
    rows = [row for window in native['running_windows'] for row in window['rows']]
    io.require(motion['schema'] in ('running-native-component-seam-audit.v2', 'running-native-component-seam-audit.v3') and
        motion['observation'] == native_ref and motion['candidate'] == native['demo'] and
        motion['source_clock_kind'] == 'exact_recipe_body_and_typed_component_identity' and
        motion['source_clock_added_offset'] == 0 and motion['excluded_observation_frames'] == 0 and
        not motion.get('source_domain_filter') and not motion['missing_source_motion_fields'] and
        len(rows) == len(motion['rows']) == len(bindings) == motion['accepted_frames'] and rows,
        'Complete same-observation zero-offset source motion evidence required')
    for raw, row, binding in zip(rows, motion['rows'], bindings):
        io.require(all(row[k] == value for k, value in raw.items()) and
            row['source_active_weapon_matches'] and row['source_active_weapon_wire_handle'] == raw['active_weapon_wire_handle'] and
            row['source_body_snapshot_label'] == binding['body_packet_label'] and
            row['source_snapshot_label'] == binding['component_packet_label'],
            'Every untouched native row must retain its separate original body and live identity epochs')


def load(native_ref, native, plan, motion_path=None):
    roster_ref, roster = io.document(native['source_roster']['path'])
    io.require(roster_ref == native['source_roster'] and pin_demo(native['demo']['path']) == native['demo'],
               'Capture roster and actually played native DEM must be unchanged')
    motion_ref = None
    motion = None
    proof = None
    if motion_path is not None:
        motion_ref, motion = document(motion_path)
        producer = 'audit_running_pose_components_v7.py' if motion['schema'] == 'running-native-component-seam-audit.v3' else 'audit_running_pose_components_v6.py'
        io.require(motion['producer'] == io.pin(Path(__file__).with_name(producer)),
                   'Exact complete typed source motion auditor required')
        motion = expand_motion(motion, native_ref, native)
        bindings, proof = load_epochs(native_ref, native, motion['epoch_proof']['recipe_epochs']['path'],
                                      motion['epoch_proof']['component_state']['path'])
        io.require(proof == motion['epoch_proof'], 'Loaded native motion epoch proof must cold-recompute')
        validate_motion_rows(native_ref, native, motion, bindings)
    result = select(native, roster, plan, motion)
    io.require(pin_demo(result['original_source']['path']) == result['original_source'], 'Original source DEM changed')
    return dict(schema='native-capture-original-source-roles.v1', producer=io.pin(__file__),
        **result, source_roster=roster_ref, source_motion_audit=motion_ref, epoch_proof=proof,
        body_and_live_epochs_kept_separate=True, original_clock_offset=0,
        native_candidate_used_as_its_own_reference=result['role'] == 'genuine_reference',
        source_pose_accuracy_qualified=False, conversion_qualified=False)


def require_clock_correspondence(original_clock, native_clock):
    io.require(original_clock and all(native_clock.get(tick) == label for tick, label in original_clock.items()),
               'Every selected original source history tick must equal the native recorded packet label; no offset fit')
