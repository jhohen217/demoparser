"""Compare cached HUD poses in the reported spectator camera basis."""

import argparse
from math import cos, dist, isfinite, radians, sin
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, ordinary_path, pin, require
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .readonly_pose_metrics_v1 import angle


def in_camera(point, camera):
    """Return forward, right, and up coordinates for a Source pitch/yaw camera."""
    if len(point) != 3 or len(camera) != 5 or not all(isfinite(v) for v in (*point, *camera)):
        raise ValueError('Finite point and spectator position/pitch/yaw required')
    pitch, yaw = map(radians, camera[3:])
    x, y, z = (point[i] - camera[i] for i in range(3))
    horizontal = x * cos(yaw) + y * sin(yaw)
    return (horizontal * cos(pitch) - z * sin(pitch),
            x * sin(yaw) - y * cos(yaw),
            horizontal * sin(pitch) + z * cos(pitch))


def natural_route(opening):
    if 'route' not in opening:
        return None
    entry = opening['last_seek']
    create = opening['at_creation']['label']
    after_seek, *through_draw = [*opening['route'], *(r['barrier'] for r in opening['rows'])]
    require(entry['stable_paused_label'] and entry['destination'] == create - 1
            and after_seek['start'] == entry['destination']
            and after_seek['target'] == after_seek['reached'] == after_seek['paused'] == create,
            'Natural replay must cross the weapon create from the preceding label')
    previous = after_seek
    for step in through_draw:
        require(step['start'] == previous['paused'] and step['start'] < step['target']
                <= step['reached'] <= step['paused'], 'Natural sample route must advance from its previous pause')
        previous = step
    return dict(last_seek=entry['destination'], creation=create, final_sample=previous['paused'])


def read_run(path):
    ref, report = document(path)
    require(report['state'] == 'observations_collected' and report['owned_process_closed']
            and report['process_exit_code'] == 0 and report['alias_removed'] and report['source_unchanged']
            and report['runtime_unchanged'] and report['adapter_sources_unchanged'] and not report['failures']
            and report['frames_saved'] == report['process_memory_writes'] == report['engine_function_calls'] == 0
            and not report['dll_injection'] and report['demo_prediction_control_restored']
            and report['demo_prediction_control']['actual'] == 1 and pin_demo(report['demo']['path']) == report['demo'],
            'Exact read-only native replay and closure required')
    opening = report['continuous_opening']
    require(opening['drawhud_restored'], 'Restored console HUD control required')
    natural_route(opening)
    rows = {row['offset']: row for row in opening['rows']}
    require(len(rows) == len(opening['rows']) and 0 in rows and 1 in rows
            and all(row['barrier']['stable_paused_label'] and row['barrier']['destination'] == row['label']
                    and row['render_probe']['tick'] == row['label'] and row['render_probe']['frames_saved'] == 0
                    and row['render_probe']['viewmodel_control_restored'] for row in rows.values()),
            'Stable paused draw edges and restored viewmodel controls required')
    return ref, report, rows


def model_samples(row, role):
    model = row['hud'][role]
    require(model and model['ready'], 'Matching ready HUD scene required for camera comparison')
    snapshots = [g['models'][str(model['handle'])] for g in row['geometry']]
    return [{**sample, 'origin': in_camera(sample['origin'], row['camera']),
             'root': in_camera(sample['root'], row['camera']),
             'points': {name: in_camera(point, row['camera']) for name, point in sample['points'].items()}}
            for sample in snapshots]


def compare(a, b):
    require((a['offset'], a['item'], a['camera_inputs']['framing']) ==
            (b['offset'], b['item'], b['camera_inputs']['framing']),
            'Matched held item, recorded draw offset, and live framing required')
    row = dict(offset=a['offset'], item=a['item'], candidate_label=a['label'], control_label=b['label'],
               spectator_position_distance=dist(a['camera'][:3], b['camera'][:3]),
               spectator_pitch_yaw=a['camera'][3:], control_pitch_yaw=b['camera'][3:],
               candidate_response=a['render_probe']['toggle_changed_gt8'],
               control_response=b['render_probe']['toggle_changed_gt8'],
               candidate_repeat=a['render_probe']['repeat_changed_gt8'],
               control_repeat=b['render_probe']['repeat_changed_gt8'],
               candidate_bounds=a['render_probe']['bounds'], control_bounds=b['render_probe']['bounds'],
               world_mesh_masks=[a.get('held_mesh_mask'), b.get('held_mesh_mask')], geometry={})
    for name in ('world_animation_binding', 'ak_animation_binding'):
        if name in a and name in b:
            row[name] = {'candidate': a[name], 'control': b[name]}
    if a['hud'] is None or b['hud'] is None:
        return row
    for role in ('arms', 'selected_weapon'):
        left, right = model_samples(a, role), model_samples(b, role)
        require(len(left) == len(right) == 2 and len({w['model'] for w in (*left, *right)}) == 1,
                'Equal HUD model resources and paired pose samples required')
        require(left[0]['points'].keys() == right[0]['points'].keys(), 'Matched named HUD points required')
        row['geometry'][role] = dict(
            mesh_masks=[a['hud'][role].get('mesh_mask'), b['hud'][role].get('mesh_mask')],
            candidate_camera_origin=left[0]['origin'], control_camera_origin=right[0]['origin'],
            candidate_camera_root=left[0]['root'], control_camera_root=right[0]['root'],
            root_position_distance=dist(left[0]['root'], right[0]['root']),
            world_root_orientation_degrees=angle(left[0]['root_orientation'], right[0]['root_orientation']),
            point_distances={name: dist(point, right[0]['points'][name]) for name, point in left[0]['points'].items()},
            candidate_root_repeat=dist(left[0]['root'], left[1]['root']),
            control_root_repeat=dist(right[0]['root'], right[1]['root']))
        if 'animation_binding' in a['hud'][role] and 'animation_binding' in b['hud'][role]:
            row['geometry'][role]['animation_binding'] = {
                'candidate': a['hud'][role]['animation_binding'],
                'control': b['hud'][role]['animation_binding']}
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('candidate', 'control', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    ordinary_path(args.out.parent, (SCRATCH,))
    left_ref, left, a = read_run(args.candidate)
    right_ref, right, b = read_run(args.control)
    require(left['modules']['client.dll']['sha256'] == right['modules']['client.dll']['sha256']
            and a.keys() == b.keys(), 'Same installed renderer and requested offsets required')
    result = dict(schema='native-in-eye-camera-comparison.v1', producer=pin(__file__), candidate=left_ref,
                  control=right_ref, client=left['modules']['client.dll'], frames_saved=0,
                  candidate_natural_route=natural_route(left['continuous_opening']),
                  control_natural_route=natural_route(right['continuous_opening']),
                  rows=[compare(a[i], b[i]) for i in sorted(a)])
    print(dump(args.out, result))


if __name__ == '__main__':
    main()
