"""Observe the r22 cache through its checkpoint and first later dependent blend."""
import argparse
from pathlib import Path

from . import capture_readonly_aim_cache_2000947_v1 as previous
from .readonly_weapon_identity_2000947_v1 import PROFILE, weapon_identity
from ..demo_file_io_v1 import pin_demo
from ..numeric_report_io_v1 import document


COLD = (833, 835, 1281, 1285, 3840, 3841, 3842, 3876)
STEPPED = (3840, 3841, 3842, 3876)
STEPS = 40


def advance_blocks(send, read, observe, clock, *, start, target, mode, wire, rate):
    previous.io.require(target - start == STEPS, 'Exact checkpoint observation history required')
    blocks = []
    for at in range(start, target, 8):
        blocks.append(previous.advance_followed(send, read, observe, clock, start=at, target=at+8,
                                                mode=mode, wire=wire, rate=rate))
    return dict(start_label=start, target_label=target, step_ticks=STEPS, blocks=blocks,
                ending_pause_verified=True, fast_seek_issued=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--construction', type=Path, required=True)
    parser.add_argument('--construction-sha256', required=True)
    parser.add_argument('--role', choices=('cold', 'stepped'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io = previous.io
    ref, construction = document(args.construction)
    io.require(ref['sha256'] == args.construction_sha256.upper()
               and construction['schema'] == 'continuous-r22-aim-candidate.2000947.v1'
               and construction['checkpoint_label'] == 3841, 'Exact audited native candidate required')
    demo = construction['candidate']
    io.require(pin_demo(demo['path']) == demo, 'Exact qualified-for-test bytes required')
    actor, = [row['actor'] for row in construction['actors'] if row['actor']['pawn'] == 143]
    root = Path(__file__).parent
    _, prepared = io.document(io.SCRATCH/'task-reader-family-preparation-2000947-v1.json')
    io.require(all(io.pin(entry['path']) == entry for entry in prepared['outputs']),
               'Prepared task reader family changed')
    dependencies = [Path(entry['path']) for entry in prepared['outputs']]
    dependencies += [PROFILE, args.construction, Path(previous.__file__)]
    dependencies += [root/name for name in (
        'capture_readonly_pose_step_2000946_v4.py', 'normal_step_preroll_2000947_v4.py',
        'normal_step_preroll_2000947_v2.py', 'normal_step_preroll_2000946_v2.py',
        'observer_preroll_2000943_v1.py', 'owned_demo_prediction_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000947_v1.py',
        'readonly_observer_modes_2000947_v1.py', 'follow_observer_target_v1.py',
        'readonly_weapon_identity_2000947_v1.py',
    )]
    labels, steps = (COLD, 0) if args.role == 'cold' else (STEPPED, STEPS)
    forwarded = ['--demo', demo['path'], '--sha256', demo['sha256'], '--only-pawn', str(actor['pawn']),
                 '--follow-player', actor['player'], '--ticks', *map(str, labels), '--out', str(args.out),
                 '--fast', '--exact-seek', '--seek-timescale', '.125', '--skip-owner-inventory', '--fps-limit', '30',
                 '--weapon-identity', '--task-context', '--task-wire-state', '--task-wire-data', '--task-pose-cache',
                 '--observer-preroll-ticks', str(steps)]
    return previous.capture(
        forwarded, reader_class=previous.OwnedReader, observer_validator=previous.validate_observer_modes,
        capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
        task_readers=dict(context=previous.task_context, cache=previous.task_pose_cache,
                          wire=previous.task_wire_state, identity=weapon_identity),
        preroll_runner=advance_blocks, console_control=previous.Control(1))


if __name__ == '__main__':
    raise SystemExit(main())
