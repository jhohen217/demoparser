"""Enter the round checkpoint cold, then step into the same dependent blend."""
import argparse
from pathlib import Path

from . import capture_readonly_aim_cache_2000947_v1 as host
from .capture_readonly_aim_through_checkpoint_2000947_v1 import STEPPED, STEPS
from .readonly_weapon_identity_2000947_v1 import weapon_identity
from ..demo_file_io_v1 import pin_demo
from ..numeric_report_io_v3 import document


CHECKPOINT = 3841
ENDPOINT = STEPPED[-1]
FROM_CHECKPOINT_STEPS = ENDPOINT-CHECKPOINT


def advance_from_checkpoint(send, read, observe, clock, *, start, target, mode, wire, rate):
    host.io.require((start, target) == (CHECKPOINT, ENDPOINT), 'Exact checkpoint entry and endpoint required')
    blocks = []
    for at in range(start, target, 8):
        blocks.append(host.advance_followed(send, read, observe, clock, start=at, target=min(at+8, target),
                                            mode=mode, wire=wire, rate=rate))
    return dict(start_label=start, target_label=target, step_ticks=FROM_CHECKPOINT_STEPS, blocks=blocks,
                ending_pause_verified=True, fast_seek_issued=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--stepped', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    ref, stepped = document(args.stepped)
    demo = stepped['demo']
    pawn, = stepped['selected_pawns']
    host.io.require(stepped['owned_process_closed'] and stepped['process_exit_code'] == 0 and not stepped['failures']
                    and stepped['demo_prediction_control_restored'] and stepped['observer_preroll_ticks'] == STEPS
                    and [row['actual_paused_console_label'] for row in stepped['samples']] == list(STEPPED)
                    and stepped['samples'][-1]['observer_preroll_witness']['start_label'] < CHECKPOINT
                    and pin_demo(demo['path']) == demo and pawn == 143,
                    'Closed across-checkpoint control for the exact playback bytes required')
    parents = stepped['adapter_sources']
    host.io.require(all(host.io.pin(entry['path']) == entry for entry in parents) and host.io.pin(args.stepped) == ref,
                    'Across-checkpoint reader sources changed')
    dependencies = [args.stepped]+[Path(entry['path']) for entry in parents]
    forwarded = ['--demo', demo['path'], '--sha256', demo['sha256'], '--only-pawn', str(pawn),
                 '--follow-player', stepped['follow_player'], '--ticks', str(ENDPOINT), '--out', str(args.out),
                 '--fast', '--exact-seek', '--seek-timescale', '.125', '--skip-owner-inventory', '--fps-limit', '30',
                 '--weapon-identity', '--task-context', '--task-wire-state', '--task-wire-data', '--task-pose-cache',
                 '--observer-preroll-ticks', str(FROM_CHECKPOINT_STEPS)]
    return host.capture(
        forwarded, reader_class=host.OwnedReader, observer_validator=host.validate_observer_modes,
        capture_family='2000947', adapter_source=Path(__file__), adapter_dependencies=dependencies,
        task_readers=dict(context=host.task_context, cache=host.task_pose_cache,
                          wire=host.task_wire_state, identity=weapon_identity),
        preroll_runner=advance_from_checkpoint, console_control=host.Control(1))


if __name__ == '__main__':
    raise SystemExit(main())
