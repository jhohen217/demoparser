"""Read paired scene bindings at explicit paused r22 labels on 2000948."""

import argparse
import json
from pathlib import Path
import sys

from ..audit_scene_binding_census_2000947_v1 import assess
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v3 import document
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_scene_binding_census_2000948_v1 import CensusReader


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    parser.add_argument('--paired-owner-inventory', action='store_true', required=True)
    parser.add_argument('--fast', action='store_true', required=True)
    parser.add_argument('--exact-seek', action='store_true', required=True)
    parser.add_argument('--fps-limit', type=int, choices=(30,), required=True)
    selected = parser.parse_args(args)
    io.require(1 <= len(selected.ticks) <= 5 and len(selected.ticks) == len(set(selected.ticks)),
               'At most five unique paused census labels required')
    here = Path(__file__).parent
    dependencies = [here/name for name in (
        'readonly_scene_binding_census_2000948_v1.py', 'readonly_pose_2000948_v1.py',
        'readonly_scene_owner_2000948_v1.py', 'readonly_observer_modes_2000948_v1.py',
        'readonly_scene_binding_census_2000947_v1.py', 'readonly_scene_binding_census_2000947_v2.py',
        'readonly_pose_2000947_v1.py', 'readonly_task_resources_2000947_v1.py',
        'capture_readonly_pose_step_2000946_v4.py',
    )]
    dependencies += [here.parent/name for name in (
        'readonly_scene_metadata_v1.py', 'profiles/scene_resource_bindings_2000948.json',
        'profiles/observer_modes_2000948.json',
    )]
    result = capture(args, reader_class=CensusReader, observer_validator=validate_observer_modes,
                     capture_family='2000948', adapter_source=Path(__file__),
                     adapter_dependencies=dependencies, task_readers={})
    if result:
        return result
    native_ref, native = document(selected.out/'result.json')
    io.require(native['demo']['sha256'] == selected.sha256.upper(), 'Native candidate changed')
    report = assess(native, dict(role='candidate', ticks=selected.ticks))
    with (selected.out/'scene-audit.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(dict(native=native_ref, **report), stream, indent=2)
        stream.write('\n')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
