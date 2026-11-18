"""Guarded clocked capture with faster polling and deferred in-window report I/O."""
import sys
from pathlib import Path
from .capture_readonly_pose_stream_2000946_v1 import main as capture
from .readonly_clocked_pose_2000946_v1 import ClockedReader
from .readonly_observer_modes_2000946_v1 import validate_observer_modes
from .readonly_animtask_context_2000946_v1 import task_context
from .readonly_task_wire_state_2000946_v1 import task_wire_state
from .readonly_task_resources_2000946_v1 import task_resources
from .readonly_task_masks_2000946_v1 import task_masks
from .readonly_task_pose_cache_2000946_v1 import task_pose_cache
from .readonly_weapon_identity_2000946_v1 import weapon_identity
from .validate_recorded_reference_2000946_v2 import validate as validate_recording
from ..current_capture_2000938 import destination_dockcase_v1 as io

ALLOWED={'--out','--ticks','--demo','--sha256','--follow-player','--only-pawn',
         '--settle','--skip-owner-inventory','--fast','--exact-seek','--seek-timescale',
         '--observer-modes','--fps-limit','--control-recording','--task-context','--task-wire-state','--task-wire-data',
         '--task-resources','--task-resource-indices','--task-mask-bindings','--task-pose-cache','--weapon-identity',
         '--run-seconds','--run-timescale','--run-sample-limit','--label-boundaries'}


def checked_arguments(argv):
    for arg in argv:
        if arg.startswith('--')and arg.split('=',1)[0]not in ALLOWED:
            raise ValueError('Unqualified current-build capture option: '+arg)
    if '--skip-owner-inventory'not in argv:
        raise ValueError('Current capture requires --skip-owner-inventory')
    return argv


def main(argv=None):
    return capture(checked_arguments(list(sys.argv[1:]if argv is None else argv)),
        reader_class=ClockedReader,observer_validator=validate_observer_modes,
        capture_family='2000946',adapter_source=Path(__file__),
        adapter_dependencies=[Path(__file__).with_name('readonly_pose_2000946_v1.py'),
            Path(__file__).with_name('readonly_scene_owner_2000946_v1.py'),
            Path(__file__).parents[1]/'readonly_pose_metrics_v1.py',
            Path(__file__).with_name('follow_observer_target_v1.py'),
            *[Path(__file__).with_name(name+'_2000946_v1.py')for name in ('readonly_animtask_context',
                'readonly_task_wire_state','readonly_task_resources','readonly_task_masks','readonly_task_pose_cache',
                'readonly_weapon_identity','validate_recorded_reference')],
            Path(__file__).with_name('validate_recorded_reference_2000946_v2.py')],
        task_readers=dict(context=task_context,wire=task_wire_state,resources=task_resources,
            masks=task_masks,cache=task_pose_cache,identity=weapon_identity),
        task_inventory=io.SCRATCH/'current-installed-animation-names-2000946-v1.json',
        recording_validator=validate_recording)


if __name__=='__main__':raise SystemExit(main())
