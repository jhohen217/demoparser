"""Compare world weapon attachment at matched native draw ages in chase view."""
import argparse
from collections import defaultdict
from math import dist, isfinite
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, ordinary_path, pin, require
from .current_capture_2000939.readonly_observer_modes_2000948_v1 import CHASE
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document


ENABLED_WORLD_FLAGS = dict(m_bIsRenderingWithViewModels=0, m_bEnableRendering=1,
                           m_bInterpolationReadyToDraw=1)


def sample_grip(rows, *, forward, knife, rifle):
    require(rows, 'At least one observed chase phase is required')
    phases = defaultdict(list)
    first_rifle = first_return = None
    root = rows[0]['pose']['pawn_root']
    for row in rows:
        handle, label = row['held'], row['label']
        require(handle in (knife, rifle) and row['item'] == (7 if handle == rifle else 59),
                'Observed weapon differs from the declared AK and knife generations')
        if handle == rifle:
            require(first_return is None, 'Unexpected extra rifle draw in this scope')
            if first_rifle is None:
                first_rifle = label
            action = 'ak_draw'
        elif first_rifle is None:
            action = 'knife_before_draw'
        else:
            if first_return is None:
                first_return = label
            action = 'knife_return'
        if action == 'knife_before_draw':
            # The outgoing knife may have been drawn long before either
            # recording window. Match its settled pose by the source edge.
            age = (label - forward) * 4
        else:
            require(row['state'] == 11, 'The observed incoming weapon must be in draw state')
            age = (row['clock_time'] - row['stamp']) * 256
            require(isfinite(age) and abs(age-round(age)) < .0001, 'Exact quarter-tick weapon age required')
            age = round(age)
        position = row['pose']['world_grip_distance']
        rotation = row['pose']['world_grip_angle']
        require(isfinite(position) and isfinite(rotation) and 0 <= position and 0 <= rotation <= 180,
                'Finite world attachment measurements required')
        phases[action, age].append(row)
    require(first_rifle is not None and first_return is not None, 'Both observed switches required')
    result = {}
    for key, samples in phases.items():
        positions = [row['pose']['world_grip_distance'] for row in samples]
        rotations = [row['pose']['world_grip_angle'] for row in samples]
        ready = {role: all(row['resident'][role+'_render']['present']
                           and row['resident'][role+'_render']['flags'] == ENABLED_WORLD_FLAGS
                           for row in samples) for role in ('pawn', 'weapon')}
        result[key] = dict(samples=len(samples), distance=[min(positions), max(positions)],
                           angle=[min(rotations), max(rotations)], render_components_ready=ready)
    return dict(first_rifle_offset=first_rifle-forward, first_knife_return_offset=first_return-forward,
                samples=len(rows), display_frames=len({row['frame'] for row in rows}), start_root=root,
                pawn_world_motion=max(dist(root,row['pose']['pawn_root']) for row in rows),
                pawn_and_weapon_predictability=sorted({(row['resident']['pawn_predictable'],row['predictable']) for row in rows})), result


def opened_capture(path, *, role, forward, prediction, knife, rifle):
    reference,capture = document(path)
    require(capture['state'] == 'observations_collected' and capture['owned_process_closed']
            and capture['alias_removed'] and capture['source_unchanged'] and capture['runtime_unchanged']
            and capture['adapter_sources_unchanged'] and capture['frame_time_controls_restored']
            and capture['demo_prediction_control_restored'] and capture['process_exit_code'] == 0
            and capture['frames_saved'] == capture['engine_function_calls'] == capture['process_memory_writes'] == 0
            and not capture['dll_injection'] and not capture['failures']
            and capture['modules']['client.dll']['sha256'] == CLIENT_SHA
            and capture['fixed_frame_time'] == .00390625 and pin_demo(capture['demo']['path']) == capture['demo'],
            'Exact live capture and clean restored shutdown required')
    opening = capture['continuous_opening']
    require(opening['role'] == role and opening['camera_mode'] == CHASE
            and opening['prediction'] == capture['demo_prediction_control']['actual'] == prediction,
            'Expected chase and prediction modes required')
    if role == 'stock':
        require(capture['schema'] == 'owned-readonly-genuine-control-playback.2000948.v1',
                'Genuine current recording required for stock comparison')
    window, = [row for row in opening['windows'] if 'compositor' in row]
    require(window['followed']['mode'] == CHASE and window['compositor']['exit_code'] == 0,
            'Exact followed chase mode and closed compositor capture required')
    rows = [row for row in window['rows'] if forward-4 <= row['label'] <= forward+12]
    frames = dict.fromkeys((row['label'],row['frame']) for row in rows)
    require([label for label,_ in frames] == [label for label in range(forward-4,forward+13) for _ in range(4)],
            'All four native phases at each label required')
    return reference, sample_grip(rows,forward=forward,knife=knife,rifle=rifle)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for role in ('candidate','stock'):
        parser.add_argument('--'+role,type=Path,required=True)
        for field in ('forward','knife','rifle'):
            parser.add_argument('--'+role+'-'+field,type=int,required=True)
    parser.add_argument('--prediction',choices=(0,1),type=int,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args(argv)
    ordinary_path(args.out.parent,(SCRATCH,))
    require(not args.out.exists(),'Fresh chase comparison required')
    inputs = {}
    for role in ('candidate','stock'):
        config = {key: getattr(args,role+'_'+key) for key in ('forward','knife','rifle')}
        inputs[role] = opened_capture(getattr(args,role),role=role,prediction=args.prediction,**config)
    (candidate_ref,(candidate,left)),(stock_ref,(stock,right)) = inputs.values()
    require(candidate['pawn_and_weapon_predictability'] == stock['pawn_and_weapon_predictability'],
            'Stock and converted must exercise the same actual native prediction branches')
    rows = []
    for action,age in sorted(left.keys() | right.keys()):
        candidate_measurement, stock_measurement = left.get((action,age)), right.get((action,age))
        rows.append(dict(action=action, age_quarters=age, candidate=candidate_measurement, stock=stock_measurement,
                         paired=candidate_measurement is not None and stock_measurement is not None))
    print(dump(args.out,dict(schema='native-chase-grip-variants.v1',producer=pin(__file__),
        candidate=candidate_ref,stock=stock_ref,requested_prediction=args.prediction,candidate_timeline=candidate,
        stock_timeline=stock,initial_root_difference=dist(candidate['start_root'],stock['start_root']),
        phases=rows, frames_saved=0, rendered_weapon_geometry_qualified=False, conversion_qualified=False)))


if __name__ == '__main__':
    main()
