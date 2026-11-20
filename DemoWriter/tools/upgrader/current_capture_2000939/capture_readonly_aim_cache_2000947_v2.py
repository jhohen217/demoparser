"""Sample a declared Aim cache transition with typed held-weapon evidence."""
import argparse
from pathlib import Path

from . import capture_readonly_aim_cache_2000947_v1 as previous
from .readonly_weapon_identity_2000947_v1 import PROFILE, weapon_identity
from ..demo_file_io_v1 import pin_demo
from ..numeric_report_io_v1 import document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--cohort', type=Path, required=True)
    parser.add_argument('--cohort-sha256', required=True)
    parser.add_argument('--pawn', required=True, type=int)
    parser.add_argument('--role', choices=('baseline', 'seeded', 'alternate'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io = previous.io
    ref, cohort = document(args.cohort)
    io.require(ref['sha256'] == args.cohort_sha256.upper()
               and cohort['schema'] == 'continuous-r22-aim-cache-cohort.2000947.v1',
               'Exact declared cohort required')
    case, = [case for case in cohort['cases'] if case['actor']['pawn'] == args.pawn]
    role = args.role
    demo = cohort['baseline'] if role == 'baseline' else cohort['variants'][role]['candidate']
    io.require(pin_demo(demo['path']) == demo, 'Exact role demo required')
    endpoint = case['endpoint']
    labels = (case['first'], endpoint-1, endpoint) if role == 'seeded' else (endpoint,)
    warm_steps = 8
    io.require(all(1 < label-warm_steps < case['first'] for label in labels),
               'Ordinary steps must begin before the first publication')
    root = Path(__file__).parent
    _, prepared = io.document(io.SCRATCH/'task-reader-family-preparation-2000947-v1.json')
    io.require(all(io.pin(entry['path']) == entry for entry in prepared['outputs']),
               'Prepared task-reader family changed')
    dependencies = [Path(entry['path']) for entry in prepared['outputs']]
    dependencies += [PROFILE, args.cohort, Path(previous.__file__)]
    dependencies += [root/name for name in (
        'capture_readonly_pose_step_2000946_v4.py', 'normal_step_preroll_2000947_v4.py',
        'normal_step_preroll_2000947_v2.py', 'normal_step_preroll_2000946_v2.py',
        'observer_preroll_2000943_v1.py', 'owned_demo_prediction_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000947_v1.py',
        'readonly_observer_modes_2000947_v1.py', 'follow_observer_target_v1.py',
        'readonly_weapon_identity_2000947_v1.py',
    )]
    forwarded = ['--demo', demo['path'], '--sha256', demo['sha256'], '--only-pawn', str(args.pawn),
                 '--follow-player', case['actor']['player'], '--ticks', *map(str, labels), '--out', str(args.out),
                 '--fast', '--exact-seek', '--seek-timescale', '.125', '--skip-owner-inventory', '--fps-limit', '30',
                 '--weapon-identity', '--task-context', '--task-wire-state', '--task-wire-data', '--task-pose-cache',
                 '--observer-preroll-ticks', str(warm_steps)]
    return previous.capture(
        forwarded, reader_class=previous.OwnedReader, observer_validator=previous.validate_observer_modes,
        capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
        task_readers=dict(context=previous.task_context, cache=previous.task_pose_cache,
                          wire=previous.task_wire_state, identity=weapon_identity),
        preroll_runner=previous.advance_followed, console_control=previous.Control(1))


if __name__ == '__main__':
    raise SystemExit(main())
