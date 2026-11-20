"""Audit paired model bindings at held windows from an original-demo probe plan."""

import argparse
import json
from pathlib import Path

from ..audit_scene_binding_census_2000947_v1 import assess
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_report_io_v3 import document
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_scene_binding_census_2000948_v1 import CensusReader
from .readonly_scene_owner_2000948_v1 import CLIENT_SHA
from .readonly_weapon_identity_2000948_v1 import weapon_identity


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    args = parser.parse_args(argv)
    io.require(1 <= len(args.ticks) <= 5 and len(args.ticks) == len(set(args.ticks)),
               'One to five distinct source probe labels required')
    here = Path(__file__).parent
    dependencies = [here/name for name in (
        'readonly_scene_binding_census_2000948_v1.py', 'readonly_pose_2000948_v1.py',
        'readonly_scene_owner_2000948_v1.py', 'readonly_observer_modes_2000948_v1.py',
        'readonly_scene_binding_census_2000947_v1.py', 'readonly_scene_binding_census_2000947_v2.py',
        'readonly_pose_2000947_v1.py', 'readonly_task_resources_2000947_v1.py',
        'capture_readonly_pose_step_2000946_v4.py', 'owned_demo_prediction_2000947_v1.py',
        'follow_observer_target_v1.py', 'readonly_weapon_identity_2000948_v1.py',
        'weapon_probe_schedule_2000943_v1.py',
    )]
    dependencies += [here.parent/name for name in (
        'readonly_scene_metadata_v1.py', 'profiles/scene_resource_bindings_2000948.json',
        'profiles/observer_modes_2000948.json', 'profiles/weapon_identity_2000948.json',
        'exact_seek_console_barrier_v1.py', 'audit_scene_binding_census_2000947_v1.py',
    )]
    options = [
        '--source-weapon-plan', str(args.plan), '--out', str(args.out),
        '--exact-seek', '--opening-tick', '0', '--fast', '--paired-owner-inventory',
        '--weapon-identity', '--fps-limit', '30', '--observer-modes', '2', '--seek-timescale', '.01',
        '--probe-ticks', *map(str, args.ticks),
    ]
    code = capture(
        options, reader_class=CensusReader, observer_validator=validate_observer_modes,
        capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=dependencies,
        task_readers={'identity': weapon_identity}, console_control=Control(1),
        exact_seek_waiter=wait_exact_seek,
    )
    if code:
        return code
    native_ref, native = document(args.out/'result.json')
    io.require(native['modules']['client.dll']['sha256'] == CLIENT_SHA
               and native['original_source_unchanged'] and native['source_plan_unchanged']
               and native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] == 0
               and not native['dll_injection'] and native['demo_prediction_control_restored'],
               'Exact read-only session with restored controls required')
    report = assess(native, dict(role='source_planned_candidate', ticks=args.ticks))
    with (args.out/'scene-audit.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(dict(native=native_ref, demo=native['demo'], **report), stream, indent=2, allow_nan=False)
        stream.write('\n')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
