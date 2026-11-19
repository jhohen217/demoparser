"""Cold-check the actual scene rotation ring, source binding and native setter bound.

This is a rotation-channel diagnostic. It does not qualify translation, setter
hysteresis, native body poses, continuity limits or a converted demo.
"""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .capture_source_roles_v3 import load as load_source_roles
from .current_capture_2000939.readonly_combined_pose_phase_2000947_v4 import entries
from .current_capture_2000939.qangle_history_records_2000947_v1 import layout
from .replay_scene_rotation_history_v4 import replay, angles
from .source_sampled_aim_2000947_v1 import angular_error, body_angles
from .replay_body_pose_history_2000947_v1 import replay as replay_body
from .qangle_replay_policy_v4 import prediction as replay_eye


def reparse(scene):
    """Reconstruct only active storage, preserving the native slot indirection."""
    header = bytes.fromhex(scene['context_header_hex'])
    info = layout(header)
    io.require(scene['layout'] == dict(info, bytes=info['capacity']*104, value_stride=96),
               'Original bounded scene ring layout required')
    raw = bytearray(info['capacity']*104)
    records, values = {}, {}
    for point in scene['entries']:
        physical, slot = point['physical_index'], point['value_slot']
        io.require(0 <= physical < info['capacity'] and 0 <= slot < info['capacity'], 'Bounded original ring slots required')
        record, value = bytes.fromhex(point['record_hex']), bytes.fromhex(point['value_hex'])
        io.require(len(record) == 8 and len(value) == 96 and physical not in records and
                   (slot not in values or values[slot] == value), 'Unique consistent active scene storage required')
        records[physical], values[slot] = record, value
        raw[physical*8:physical*8+8] = record
        offset = info['capacity']*8+slot*96
        raw[offset:offset+96] = value
    io.require(entries(header, raw) == scene['entries'], 'Every active original scene record must reparse exactly')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'observation', 'body-audit', 'eye-audit', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--source-motion-audit', type=Path)
    args = parser.parse_args(argv)
    pr, plan = io.document(args.plan)
    nr, native = document(args.observation)
    br, body = document(args.body_audit)
    er, eye = document(args.eye_audit)
    source_roles = load_source_roles(nr, native, plan, args.source_motion_audit)
    io.require(native['demo'] == plan['source'] == body['source'] == eye['native_demo'] == pin_demo(native['demo']['path']) and
               eye['source'] == source_roles['original_source'] and body['source_roles'] == eye['source_roles'] == source_roles and body['observation'] == eye['observation'] == nr and
               body['recipe_epochs'] == eye['recipe_epochs'] and body['plan'] == pr and
               body['all_observed_pose_replay_bit_exact'] and eye['replay_check_pass'] and
               not native['failures'] and native['owned_process_closed'] and native['process_exit_code'] == 0,
               'Same complete genuine native body/eye source required')
    io.require(all(native[k] for k in ('source_unchanged', 'runtime_unchanged', 'adapter_sources_unchanged',
        'alias_removed', 'fps_limit_controls_restored', 'demo_prediction_control_restored')) and
        all(io.pin(ref['path']) == ref for ref in native['adapter_sources']), 'Restored unchanged native observation required')
    root = Path(__file__).parent
    io.require(body['producer'] == io.pin(root/'audit_body_pose_history_v9.py') and
               eye['producer'] == io.pin(root/'audit_qangle_history_v10.py'), 'Exact current component auditors required')
    sr, scene_profile = io.document(root/'profiles/scene_transform_history_2000947_v1.json')
    vr, profile = io.document(root/'profiles/scene_transform_history_2000947_v2.json')
    reset_ref, reset_profile = io.document(root/'profiles/scene_transform_history_2000947_v3.json')
    io.require(reset_ref == plan['scene_reset_profile'] and reset_profile['previous_profile'] == vr and
               reset_profile['producer'] == io.pin(reset_profile['producer']['path']), 'Bound native newest-reset path required')
    io.require(sr == plan['scene_profile'] == profile['original_profile'] and
               all(io.pin(p['producer']['path']) == p['producer'] for p in (scene_profile, profile)) and
               io.pin(profile['client']['path']) == profile['client'], 'Exact installed native scene primitive proof required')
    _, angle_design = io.document(Path(eye['design']['path']))
    allowance = angle_design['maximum_angle_error_degrees']
    io.require(allowance == 8*2**-16 and profile['qangle_profile'] == eye['native_blend_profile'],
               'Unchanged source-angle primitive allowance required')
    rows = [r for window in native['running_windows'] for r in window['rows']]
    io.require(len(rows) == len(body['replay_checks']) == len(eye['rows']), 'Every unfiltered native sample required')
    checked, matches, proxy_failures = [], [], []
    for row, body_check, eye_check in zip(rows, body['replay_checks'], eye['rows']):
        h = row['graph_fields']['_observed_body_pose_history']
        scene, argument, g = h['scene_transform_history'], h['call_argument_observation'], h['procedural_eye']
        io.require(row['demo_label'] == body_check['label'] == eye_check['demo_label'] and
                   scene['profile'] == sr and scene['reset_profile'] == reset_ref and h['two_pass_equal'] and
                   h['body_and_eye_observed_in_same_recipe_pose_bracket'] and g['scene_parent_raw'] == 0,
                   'Same unparented scene/body/eye observation required')
        actual_body = replay_body(h)
        io.require(actual_body.pop('predicted_hex') == h['cached_output']['transforms_hex'] and
                   all(body_check[k] == v for k, v in actual_body.items()) and
                   replay_eye(g, profile['blend_constants']) == eye_check['prediction'], 'Cold component replay differs')
        for history in scene['histories']:
            reparse(history)
        io.require(argument['requested_time'] == g['requested_time'] ==
                   row['graph_fields']['_observation_clock']['before']['time_candidate'], 'Actual paired sampler times required')
        original_samples = []
        for point in [p for history in scene['histories'] for p in history['entries']]:
            tick = point['tick']
            label = eye['source_packet_clock'].get(str(tick))
            io.require(label is not None and point['seconds'] == tick/64, 'Original explicit server history timestamp required')
            source = eye['source_body_angle_values'][str(label)]
            sampled = angles(struct.unpack_from('<4f', bytes.fromhex(point['value_hex']), 0x10))
            error = angular_error(sampled, source)
            item = dict(history_tick=tick, source_label=label, source_angles=source,
                        native_snapshot_angles=sampled, error_degrees=error,
                        within_unchanged_angle_primitive_allowance=error <= allowance, source_tick_offset=0)
            matches.append(item)
            original_samples.append(item)
        predicted = replay(scene, argument, profile['blend_constants'])
        supported = 'predicted_hex' in predicted
        cache_expected = predicted.get('interpolator_cache_should_match', False)
        exact = (predicted['predicted_hex'] == bytes.fromhex(scene['output_hex'])[0x10:0x20].hex()) if supported and cache_expected else None
        error = angular_error(predicted['predicted_angles'], scene['scene_local_rotation']) if supported else None
        io.require(scene['scene_local_rotation'] == scene['scene_absolute_rotation'] == g['body_abs_angles'],
                   'Actual unparented local/absolute setter output must agree')
        proxy = body_angles(actual_body, eye['source_packet_clock'], eye['source_body_angle_values'], profile['blend_constants'])
        proxy_error = angular_error(proxy, g['body_abs_angles'])
        if proxy_error > allowance:
            proxy_failures.append(dict(label=row['demo_label'], client_frame=row['client_frame'],
                source_pose_ring_proxy=proxy, observed_scene_angles=g['body_abs_angles'], error_degrees=proxy_error))
        checked.append(dict(label=row['demo_label'], client_frame=row['client_frame'], prediction=predicted,
            quaternion_bit_exact=exact, interpolator_cache_should_match=cache_expected, source_snapshots=original_samples, scene_setter_error_degrees=error,
            within_native_setter_deadband=(supported and error < profile['native_angle_setter_deadband']),
            pose_ring_proxy_error_degrees=proxy_error, setter_hysteresis_replayed=False))
    missing = [dict(start=w['requested_tick'], labels=sorted(set(range(w['requested_tick'], w['requested_tick']+32))-
                {r['demo_label'] for r in w['rows']})) for w in native['running_windows']]
    summary = dict(rows=len(rows), replay_classifications=dict(collections.Counter(r['prediction']['classification'] for r in checked)),
        quaternion_bit_exact_rows=sum(r['quaternion_bit_exact'] is True for r in checked),
        interpolation_cache_rows=sum(r['interpolator_cache_should_match'] for r in checked),
        secondary_newest_reset_rows=sum(r['prediction'].get('branch') == 'secondary_newest_reset' for r in checked),
        unmodelled_rows=sum('predicted_hex' not in r['prediction'] for r in checked), source_snapshot_points=len(matches),
        source_snapshot_points_within_unchanged_angle_allowance=sum(r['within_unchanged_angle_primitive_allowance'] for r in matches),
        maximum_source_snapshot_angle_error=max(r['error_degrees'] for r in matches),
        maximum_scene_setter_angle_error=max((r['scene_setter_error_degrees'] for r in checked
            if r['scene_setter_error_degrees'] is not None), default=None),
        within_native_setter_deadband_rows=sum(r['within_native_setter_deadband'] for r in checked),
        failed_old_pose_ring_proxy_rows=len(proxy_failures), missing_labels=sum(len(w['labels']) for w in missing))
    result = dict(schema='native-scene-rotation-history-audit.2000947.v4', producer=io.pin(__file__),
        observation=nr, plan=pr, body_audit=br, eye_audit=er, source=source_roles['original_source'], native_demo=native['demo'], source_roles=source_roles, scene_profile=sr,
        blend_profile=vr, reset_profile=reset_ref, rotation_replay=io.pin(root/'replay_scene_rotation_history_v4.py'),
        angle_primitive_allowance=allowance, native_setter_deadband=profile['native_angle_setter_deadband'],
        rows=checked, summary=summary, missing_labels=missing, failed_pose_ring_proxy_rows=proxy_failures,
        native_rotation_channel_exact=all(r['quaternion_bit_exact'] is True for r in checked),
        all_modelled_rows_consistent=all('predicted_hex' in r['prediction'] and
            (not r['interpolator_cache_should_match'] or r['quaternion_bit_exact'] is True) and
            r['within_native_setter_deadband'] for r in checked),
        source_snapshot_angles_checked=all(r['within_unchanged_angle_primitive_allowance'] for r in matches),
        setter_bound_compatible=all(r['within_native_setter_deadband'] for r in checked),
        full_transform_replay_qualified=False, setter_hysteresis_replayed=False, source_clock_offset_fitted=False,
        seam_limits_changed=False, full_source_pose_accuracy_qualified=False,
        new_seam_gate_qualified=False, conversion_qualified=False, promoted=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
