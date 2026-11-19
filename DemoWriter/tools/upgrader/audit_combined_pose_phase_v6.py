"""Bind source-derived body/eye Aim to actual scene sampler selection.

This genuine-reference diagnostic preserves every row and every native metric.
It does not admit a replacement seam gate or qualify converted body poses.
"""
import argparse
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .capture_source_roles_v3 import load as load_source_roles
from .verify_procedural_eye_geometry_2000947_v1 import verify_row
from .port.port_client_static import Image
from .replay_body_pose_history_2000947_v1 import replay as body_replay
from .replay_scene_rotation_history_v4 import replay as scene_replay
from .qangle_replay_policy_v4 import prediction as eye_replay
from .source_sampled_aim_v3 import scene_angles, angular_error, source_relative, step


def require_direct_source_eye(native_angles, source_angles):
    io.require(struct.pack('<3f', *native_angles) == struct.pack('<3f', *source_angles),
               'Exact original-source direct network eye angles required')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'observation', 'body-audit', 'eye-audit', 'scene-audit', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--source-motion-audit', type=Path)
    args = parser.parse_args(argv)
    pr, plan = io.document(args.plan)
    nr, native = document(args.observation)
    br, body = document(args.body_audit)
    er, eye = document(args.eye_audit)
    sr, scene = document(args.scene_audit)
    source_roles = load_source_roles(nr, native, plan, args.source_motion_audit)
    root = Path(__file__).parent
    io.require(body['observation'] == eye['observation'] == scene['observation'] == nr and
        scene['body_audit'] == br and scene['eye_audit'] == er and body['plan'] == scene['plan'] == pr and
        body['source'] == eye['native_demo'] == scene['native_demo'] == native['demo'] == plan['source'] == pin_demo(native['demo']['path']) and
        eye['source'] == scene['source'] == source_roles['original_source'] and
        body['source_roles'] == eye['source_roles'] == scene['source_roles'] == source_roles and body['all_observed_pose_replay_bit_exact'] and
        eye['replay_check_pass'] and scene['all_modelled_rows_consistent'] and scene['source_snapshot_angles_checked'],
        'Same complete genuine source, body, eye and scene evidence required')
    io.require(scene['producer'] == io.pin(root/'audit_scene_rotation_history_v6.py') and
        body['producer'] == io.pin(root/'audit_body_pose_history_v9.py') and
        eye['producer'] == io.pin(root/'audit_qangle_history_v10.py') and not native['failures'] and
        native['owned_process_closed'] and native['process_exit_code'] == 0 and
        all(native[k] for k in ('source_unchanged', 'runtime_unchanged', 'adapter_sources_unchanged', 'alias_removed',
            'fps_limit_controls_restored', 'demo_prediction_control_restored')) and
        all(io.pin(r['path']) == r for r in native['adapter_sources']), 'Bound restored immutable capture required')
    _, angle_profile = io.document(Path(eye['native_blend_profile']['path']))
    _, angle_design = io.document(Path(eye['design']['path']))
    allowance = angle_design['maximum_angle_error_degrees']
    io.require(allowance == scene['angle_primitive_allowance'] == 8*2**-16 and
        scene['rotation_replay'] == io.pin(root/'replay_scene_rotation_history_v4.py'), 'Unchanged native primitives required')
    rr, recipes = document(body['recipe_epochs']['path'])
    gr, geometry_profile = io.document(root/'profiles/procedural_eye_2000947_v1.json')
    image = Image(Path(geometry_profile['client']['path']), geometry_profile['client']['sha256'])
    sentinel = struct.unpack('<f', image.read(geometry_profile['globals']['sampler_sentinel'], 4))[0]
    io.require(rr == body['recipe_epochs'] == eye['recipe_epochs'] and recipes['observation'] == nr,
               'Exact same-observation original recipe provenance required')
    rows = [r for w in native['running_windows'] for r in w['rows']]
    io.require(len(rows) == len(body['replay_checks']) == len(eye['rows']) == len(scene['rows']) == len(recipes['rows']),
               'Every unfiltered original observation required')
    checked = []
    for raw, b, e, s, recipe in zip(rows, body['replay_checks'], eye['rows'], scene['rows'], recipes['rows']):
        h = raw['graph_fields']['_observed_body_pose_history']
        io.require(raw['demo_label'] == b['label'] == e['demo_label'] == s['label'] and
                   raw['client_frame'] == s['client_frame'], 'Exact same-frame source sampler pairing required')
        bp = body_replay(h)
        io.require(bp.pop('predicted_hex') == h['cached_output']['transforms_hex'] and
                   all(b[k] == v for k, v in bp.items()), 'Complete body replay must cold-recompute')
        sp = scene_replay(h['scene_transform_history'], h['call_argument_observation'], angle_profile['blend_constants'])
        ep = eye_replay(h['procedural_eye'], angle_profile['blend_constants'])
        io.require(sp == s['prediction'] and ep == e['prediction'] and
                   all(m['f32_bit_exact'] for m in e['source_matches']), 'Actual source-bound scene and eye samplers must recompute')
        io.require(raw['demo_label'] == recipe['demo_label'], 'Exact direct-source recipe label required')
        packet, = recipe['matched_packet_labels']
        source_eye = eye['source_angle_values'][str(packet)]
        g = h['procedural_eye']
        require_direct_source_eye(g['direct_network_angles'], source_eye)
        geometry = verify_row(dict(procedural_input=g, source_comparison=dict(
            native_direct_angles=g['direct_network_angles'], source_angles=source_eye, f32_bit_exact=True)),
            geometry_profile, sentinel)
        io.require(geometry['cache_time_matches'] and g['profile'] == gr and g['scene_parent_raw'] == 0 and
            g['loaded_scene_angle_fields'] == dict(m_pParent=0x38, m_angAbsRotation=0xd4,
                m_angRotation=0xb8, m_nodeToWorld=0x10), 'Loaded named source/geometry/cache controls required')
        original = scene_angles(sp, eye['source_packet_clock'], eye['source_body_angle_values'], angle_profile['blend_constants'])
        source_error = angular_error(original['angles'], sp['predicted_angles'])
        io.require(source_error <= allowance and s['within_native_setter_deadband'],
                   'Separate original-source primitive error and native setter bound required')
        clock = raw['graph_fields']['_observation_clock']['before']
        io.require(clock == h['observed_actor_clock'] and clock['time_candidate'] ==
            h['procedural_eye']['requested_time'] == h['call_argument_observation']['requested_time'],
            'Actual paired observer and sampler time required')
        checked.append(dict(label=raw['demo_label'], client_tick=raw['client_tick'], client_frame=raw['client_frame'],
            observed_time=clock['time_candidate'], body_sampled_source_angles=original['angles'],
            eye_sampled_source_angles=ep['predicted_angles'], source_scene_sample=original,
            source_sampled_relative_aim=source_relative(ep['predicted_angles'], original['angles']),
            direct_source_eye_bit_exact=True, geometry=geometry, source_scene_angle_error_degrees=source_error, native_scene_setter_error_degrees=s['scene_setter_error_degrees'],
            body_sampler=bp, scene_sampler=sp, eye_sampler=ep, source_clock_added_offset=0,
            rendered_root_basis_used_for_source_aim=False, measured_bones_used_for_source_aim=False))
    first = {}
    for row in checked:
        first.setdefault(row['label'], row)
    boundaries = []
    for row in rows:
        boundary = row.get('label_boundary')
        if boundary and boundary['demo_label'] == boundary['previous_demo_label']+1:
            before, after = first[boundary['previous_demo_label']], first[boundary['demo_label']]
            boundaries.append(dict(**step(before, after), raw_metrics=boundary))
    missing = [dict(start=w['requested_tick'], labels=sorted(set(range(w['requested_tick'], w['requested_tick']+32))-
        {r['demo_label'] for r in w['rows']})) for w in native['running_windows']]
    summary = dict(rows=len(rows), source_relative_aim_boundary_pairs=len(boundaries),
        maximum_source_scene_angle_error=max(r['source_scene_angle_error_degrees'] for r in checked),
        maximum_native_scene_setter_angle_error=max(r['native_scene_setter_error_degrees'] for r in checked),
        missing_labels=sum(len(w['labels']) for w in missing))
    result = dict(schema='combined-source-body-eye-phase-audit.2000947.v4', producer=io.pin(__file__),
        observation=nr, plan=pr, body_audit=br, eye_audit=er, scene_audit=sr, source=source_roles['original_source'], native_demo=native['demo'], source_roles=source_roles,
        recipe_epochs=rr, procedural_eye_profile=gr, sampled_aim_producer=io.pin(root/'source_sampled_aim_v3.py'), rows=checked, boundaries=boundaries,
        missing_labels=missing, summary=summary, original_source_scene_angles_used=True,
        source_sampled_relative_aim_checked=True, original_failed_seam_gates_unchanged=True,
        source_clock_offset_fitted=False, native_bones_used_as_conditioning_values=False,
        full_source_pose_accuracy_qualified=False, new_seam_gate_qualified=False, conversion_qualified=False, promoted=False)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase combined audit required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
