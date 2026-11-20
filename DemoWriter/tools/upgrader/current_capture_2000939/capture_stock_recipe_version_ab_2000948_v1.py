"""Observe native stock and recipe-version control poses at the same cadence."""

import argparse
from pathlib import Path

from ..build_stock_recipe_version_ab_v1 import FIRST, PROBE_ROLES, RESTORE, SOURCE_SHA256, TAKEOFF
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..demo_file_io_v1 import pin_demo
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..readonly_scene_metadata_v1 import number, pointer, read
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .readonly_active_task_samples_2000948_v1 import TaskReader, active_samples
from .readonly_animtask_context_2000947_v1 import task_context
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA
from .readonly_task_wire_state_2000943_v1 import read_paired_wire_state


CONTEXT_PROFILE = Path(__file__).parents[1] / 'profiles/animtask_context_2000948_v2.json'
CONTEXT_SHA = 'EE79B8948339111403272FEEB13853DD4D90CDB8EC23E6C9B81B7B656BE5EACE'
CONTEXT_SETTING = 'ag2_use_networked_serialization_context_demo'


class ObserveContextControl(Control):
    def apply(self, send, read, record):
        super().apply(send, read, record)
        record['demo_task_context_readback'] = exchange(send, read, [CONTEXT_SETTING])[-4096:]


def current_context(observer, actor):
    context = task_context(observer, actor, profile_path=CONTEXT_PROFILE, profile_sha=CONTEXT_SHA,
                           schema='readonly-animtask-context-profile.2000948.v2')
    selector = bytes.fromhex('488b05131ec0017507488b05fa1dc0010fb6485884c9742a')
    io.require(read(observer, observer.client + 0x929146, len(selector)) == selector,
               'Loaded demo/game task-context selector differs')

    def value_at(rva):
        field = observer.client + rva
        descriptor = pointer(observer, field)
        value = number(observer, descriptor + 0x58, 'B')
        io.require(value in (0, 1) and pointer(observer, field) == descriptor,
                   'Unstable native task-context boolean')
        return value

    before = observer.clock()
    demo, game = value_at(0x252af60), value_at(0x252af50)
    io.require((demo, game) == (value_at(0x252af60), value_at(0x252af50)) and
               before == observer.clock() == context['after_clock'], 'Task-context selector snapshot changed')
    return dict(context, demo_context_value=demo, game_context_value=game,
                active_tasks=active_samples(observer, actor, context))


def current_wire(observer, actor, *, read_data=False):
    return read_paired_wire_state(observer, actor, client_sha=CLIENT_SHA, controller_offset=0x510,
                                  read_data=read_data)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--study', type=Path, required=True)
    parser.add_argument('--role', choices=('stock', *PROBE_ROLES), required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--wire-only', action='store_true')
    parser.add_argument('--ledge-cohort', type=Path)
    parser.add_argument('--prediction-mode', type=int, choices=(0, 1), default=1)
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
                    sampler_phase_offset=probe.get('sampler_phase_offset', 0),
                    draw_phase_override=probe.get('draw_phase_override'))

    scripts = Path(__file__).parent
    deps = [scripts / name for name in (
        'normal_step_preroll_2000946_v2.py', 'owned_demo_prediction_2000947_v1.py',
        'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000948_v1.py',
        'observer_preroll_2000943_v1.py', 'follow_observer_target_v1.py',
        'readonly_task_wire_state_2000943_v1.py', 'owned_frame_time_2000943_v1.py',
        'readonly_animtask_context_2000947_v1.py', 'readonly_pose_2000948_v1.py',
    )]
    deps += [scripts.parent / name for name in (
        'exact_seek_console_barrier_v1.py', 'readonly_pose_metrics_v1.py',
        'profiles/observer_modes_2000948.json',
    )]
    labels = [str(TAKEOFF - 8), str(FIRST + 1)]
    if args.ledge_cohort:
        _, plan = io.document(args.ledge_cohort)
        io.require(args.role == 'stock' and args.prediction_mode == 0 and not args.wire_only and
                   plan['stock'] == record_ref and plan['demo'] == study['source'],
                   'Exact genuine stock cohort on the network path required')
        anchors = [c['takeoff'] for c in plan['cases'] if c['flight'] == 29 and c['dwell'] in (4, 5)
                   and c['yaw_shift'] >= 50 and c['draw_clocks'] == [[59821], [60629]]
                   and c['crouch_on_next_label']]
        io.require(anchors == [1213, 1428, 1643], 'Exact three turning ledge controls required')
        labels = [str(tick - 8) for tick in anchors]
        deps.append(args.ledge_cohort)
    if args.wire_only:
        observations = ['--ticks', str(FIRST + 1), str(RESTORE), '--task-wire-state', '--task-wire-data',
                        '--task-context']
    else:
        observations = ['--ticks', *labels, '--fast', '--label-boundaries',
                        '--gait-joints', '--named-joints', '--task-wire-state', '--task-wire-data',
                        '--run-timescale', '.125', '--fixed-frame-time', '.0078125',
                        '--fixed-frame-time-during-run', '--run-seconds', '1.9', '--run-sample-limit', '1500',
                        '--task-context']
    return capture(
        ['--control-recording', record_ref['path'], '--follow-player', 'NotJimmy', '--only-pawn',
         str(study['pawn']), '--observer-modes', '3', '--fps-limit', '30', '--exact-seek',
         '--seek-timescale', '.01', '--observer-preroll-ticks', '2', '--skip-owner-inventory',
         '--out', str(args.out), *observations], reader_class=TaskReader,
        observer_validator=validate_observer_modes, capture_family='2000948', adapter_source=Path(__file__),
        adapter_dependencies=[*deps, CONTEXT_PROFILE, args.study],
        console_control=ObserveContextControl(args.prediction_mode),
        exact_seek_waiter=wait_exact_seek, preroll_runner=advance_followed, recording_validator=validate,
        task_readers={'wire': current_wire, 'context': current_context})


if __name__ == '__main__':
    raise SystemExit(main())
