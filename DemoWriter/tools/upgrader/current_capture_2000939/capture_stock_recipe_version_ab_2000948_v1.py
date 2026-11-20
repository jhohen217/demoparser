"""Observe native stock and recipe-version control poses at the same cadence."""

import argparse
from pathlib import Path

from ..build_stock_recipe_version_ab_v1 import FIRST, RESTORE, SOURCE_SHA256, TAKEOFF
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..demo_file_io_v1 import pin_demo
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_task_wire_state_2000943_v1 import read_paired_wire_state


def current_wire(observer, actor, *, read_data=False):
    return read_paired_wire_state(observer, actor, client_sha=CLIENT_SHA, controller_offset=0x510,
                                  read_data=read_data)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--study', type=Path, required=True)
    parser.add_argument('--role', choices=('stock', '65538', '2', '2-phase'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--wire-only', action='store_true')
    args = parser.parse_args()
    study_ref, study = io.document(args.study)
    record_ref, record = io.document(study['recording']['path'])
    local = record['local_player']
    io.require(study['schema'] == 'stock-recipe-version-ab.v1' and record_ref == study['recording'] and
               record['schema'] == 'native-weapon-idle-control.2000948.v1' and
               record['owned_process_closed'] and record['runtime_unchanged'] and
               record['state'] == 'observations_collected' and
               study['source'] == record['recorded_demo'] and study['source']['sha256'] == SOURCE_SHA256 and
               (study['first'], study['takeoff'], study['restore']) == (FIRST, TAKEOFF, RESTORE) and
               (study['pawn'], study['pawn_wire_handle']) == (local['pawn_index'], local['pawn_wire_handle']),
               'Exact original recording and checked stock recipe study required')
    actors = {study['pawn']: study['pawn_wire_handle']}

    def validate(control, ref):
        io.require(control == record and ref == record_ref and io.pin(args.study) == study_ref and
                   pin_demo(study['source']['path']) == study['source'], 'Control input changed')
        if args.role == 'stock':
            return dict(kind='genuine', demo=study['source'], actors=actors, study=study_ref)
        probe = study['probes'][args.role]
        io.require(probe['checks']['all_target_bytes_slots_topologies_resident_verified'] and
                   probe['checks']['envelope'] == [RESTORE - FIRST + 1, 2199] and
                   len(probe['changes']) == RESTORE - FIRST,
                   'Checked bounded recipe-only derivative required')
        return dict(kind='derived_recipe_only', demo=probe['candidate'], actors=actors,
                    study=study_ref, original=study['source'],
                    target_recipe_version=int(args.role.partition('-')[0]),
                    sampler_phase_offset=probe.get('sampler_phase_offset', 0))

    scripts = Path(__file__).parent
    deps = [scripts / name for name in (
        'normal_step_preroll_2000946_v2.py', 'owned_demo_prediction_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000948_v1.py',
        'observer_preroll_2000943_v1.py', 'follow_observer_target_v1.py',
        'readonly_task_wire_state_2000943_v1.py',
    )]
    deps += [scripts.parent / name for name in (
        'exact_seek_console_barrier_v1.py', 'readonly_pose_metrics_v1.py',
        'profiles/observer_modes_2000948.json',
    )]
    if args.wire_only:
        observations = ['--ticks', str(FIRST + 1), str(RESTORE), '--task-wire-state', '--task-wire-data']
    else:
        observations = ['--ticks', str(TAKEOFF - 8), '--fast', '--label-boundaries', '--gait-joints',
                        '--run-timescale', '.125', '--fixed-frame-time', '.0078125',
                        '--fixed-frame-time-during-run', '--run-seconds', '1.9', '--run-sample-limit', '1500']
    return capture(
        ['--control-recording', record_ref['path'], '--follow-player', 'NotJimmy', '--only-pawn',
         str(study['pawn']), '--observer-modes', '3', '--fps-limit', '30', '--exact-seek',
         '--seek-timescale', '.01', '--observer-preroll-ticks', '2', '--skip-owner-inventory',
         '--out', str(args.out), *observations], reader_class=OwnedReader,
        observer_validator=validate_observer_modes, capture_family='2000948', adapter_source=Path(__file__),
        adapter_dependencies=[*deps, args.study], console_control=Control(1), exact_seek_waiter=wait_exact_seek,
        preroll_runner=advance_followed, recording_validator=validate, task_readers={'wire': current_wire})


if __name__ == '__main__':
    raise SystemExit(main())
