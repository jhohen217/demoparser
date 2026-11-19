"""Diagnostic movement-orientation inputs inside the complete current pose bracket."""
import argparse
import sys
from pathlib import Path

from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_body_orientation_inputs_2000947_v1 import CombinedReader
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .normal_step_preroll_2000947_v4 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .validate_recorded_reference_2000947_v1 import validate as validate_recording
from .prepare_combined_history_port_2000947_v1 import MODULES, stem
from ..current_capture_2000938 import destination_dockcase_v1 as io


ALLOWED = {'--out', '--control-recording', '--follow-player', '--ticks', '--demo', '--sha256', '--only-pawn',
    '--skip-owner-inventory', '--fast', '--exact-seek', '--fps-limit', '--observer-preroll-ticks',
    '--seek-timescale', '--run-seconds', '--run-timescale', '--run-sample-limit', '--label-boundaries', '--demo-predict'}


def checked_arguments(args):
    io.require(all(not arg.startswith('--') or arg.split('=', 1)[0] in ALLOWED for arg in args), 'Unported history-capture option')
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--observer-preroll-ticks', type=int, choices=(2,), required=True)
    parser.add_argument('--seek-timescale', type=float, choices=(.125,), required=True)
    parser.add_argument('--demo-predict', type=int, choices=(0,), required=True)
    parsed, _ = parser.parse_known_args(args)
    io.require(all(flag in args for flag in ('--skip-owner-inventory','--fast','--exact-seek','--label-boundaries')),
               'Complete paired fast exact-seek boundary capture required')
    return parsed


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
    def factory(process):
        return CombinedReader(process, proof_path=parsed.out/'schema-primitive-types.json')
    modules = [root/(stem(name,'2000947')+'.py') for name in MODULES]
    modules += [root/'readonly_body_orientation_inputs_2000947_v1.py', root.parent/'audit_body_yaw_updater_2000947_v1.py',io.SCRATCH/'body-yaw-updater-static-2000947-v1.json']
    modules += [root/name for name in ('validate_recorded_reference_2000947_v1.py','normal_step_preroll_2000947_v4.py','normal_step_preroll_2000946_v2.py','readonly_pose_2000947_v1.py','readonly_scene_owner_2000947_v1.py',
        'readonly_observer_modes_2000947_v1.py','procedural_eye_inputs_2000947_v1.py','qangle_history_records_2000947_v1.py',
        'capture_readonly_pose_step_2000946_v4.py','observer_preroll_2000943_v1.py','follow_observer_target_v1.py',
        'validate_recorded_reference_2000946_v1.py','validate_recorded_reference_2000946_v2.py')]
    _, rebuild = io.document(io.SCRATCH/'core-history-profile-rebuild-2000947-v1.json')
    profiles = [Path(row['profile']['path']) for row in rebuild['source_and_profile_outputs']]
    return capture(filtered, reader_class=factory, observer_validator=validate_observer_modes,
        capture_family='2000947', adapter_source=Path(__file__),
        adapter_dependencies=modules+profiles+[root.parent/'profiles/observer_modes_2000947.json',root.parent/'readonly_pose_metrics_v1.py'],
        task_readers={}, recording_validator=validate_recording, preroll_runner=advance_followed,
        console_control=Control(parsed.demo_predict))


if __name__ == '__main__':
    raise SystemExit(main())
