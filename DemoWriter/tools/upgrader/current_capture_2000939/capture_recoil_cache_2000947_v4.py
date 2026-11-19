"""Exercise the recoil consumer in fixed in-eye playback, numeric only.

The prior chase observations remain. Caches are lazy and an uninitialized cache
does not qualify the integrator. This changes camera mode only; the current
reader's pose, owner, recipe, cache and GameRules checks remain in force.
"""
import sys
from pathlib import Path

from .capture_readonly_pose_2000947_v5 import checked_arguments
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_recoil_cache_2000947_v3 import RecoilCacheReader, RULES
from .readonly_recoil_cache_2000947_v1 import EVALUATOR, CLOCK
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .normal_step_preroll_2000947_v4 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .validate_recorded_reference_2000947_v1 import validate as validate_recording


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    parsed = checked_arguments(args)
    filtered, at = [], 0
    while at < len(args):
        if args[at] == '--demo-predict':
            at += 2
            continue
        if args[at].startswith('--demo-predict='):
            at += 1
            continue
        filtered.append(args[at])
        at += 1
    root = Path(__file__).parent
    dependencies = [root/name for name in (
        'readonly_recoil_cache_2000947_v3.py', 'readonly_recoil_cache_2000947_v2.py',
        'readonly_recoil_cache_2000947_v1.py', 'readonly_recipe_epoch_2000947_v1.py',
        'readonly_clocked_pose_2000947_v1.py', 'readonly_pose_2000947_v1.py',
        'readonly_task_wire_state_2000947_v1.py', 'capture_readonly_pose_2000947_v5.py',
        'normal_step_preroll_2000947_v4.py', 'normal_step_preroll_2000947_v2.py',
        'owned_demo_prediction_2000947_v1.py', 'validate_recorded_reference_2000947_v1.py')]
    return capture(filtered+['--observer-modes', '2'], reader_class=RecoilCacheReader,
        observer_validator=validate_observer_modes, capture_family='2000947',
        adapter_source=Path(__file__), adapter_dependencies=dependencies+[EVALUATOR, CLOCK, RULES,
            root.parent/'recoil_clock_values_2000947_v1.py'],
        task_readers={}, recording_validator=validate_recording, preroll_runner=advance_followed,
        console_control=Control(parsed.demo_predict))


if __name__ == '__main__':
    raise SystemExit(main())
