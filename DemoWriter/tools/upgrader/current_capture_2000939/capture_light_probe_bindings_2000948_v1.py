"""Capture enabled light-probe volumes and their loaded texture bindings on Nuke."""

import argparse
import json
from pathlib import Path
import sys

from .. import numeric_evidence_destination_2000947_v1 as large
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..numeric_report_io_v3 import document
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_light_probe_bindings_2000948_v1 import LightProbeReader, PROFILE
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .validate_recorded_reference_2000947_v1 import validate


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(allow_abbrev=False)
    recordings = parser.add_mutually_exclusive_group(required=True)
    recordings.add_argument('--control-recording', type=Path)
    recordings.add_argument('--demo', type=Path, help='Pinned r22 candidate')
    parser.add_argument('--sha256')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--ticks', type=int, nargs='+', required=True)
    selected = parser.parse_args(args)
    io.require(bool(selected.demo) == bool(selected.sha256), 'Exact demo identity required')
    io.require(1 <= len(selected.ticks) <= 3 and len(set(selected.ticks)) == len(selected.ticks),
               'At most three unique pause labels required')
    here = Path(__file__).parent
    dependencies = [here/name for name in (
        'readonly_light_probe_bindings_2000948_v1.py', 'readonly_scene_binding_census_2000948_v1.py',
        'readonly_scene_binding_census_2000947_v1.py', 'readonly_scene_binding_census_2000947_v2.py',
        'readonly_pose_2000948_v1.py', 'readonly_pose_2000947_v1.py', 'readonly_scene_owner_2000948_v1.py',
        'readonly_task_resources_2000947_v1.py', 'readonly_observer_modes_2000948_v1.py',
        'validate_recorded_reference_2000947_v1.py', 'capture_readonly_pose_step_2000946_v4.py',
    )]
    dependencies += [PROFILE, *[here.parent/name for name in (
        'port/prove_light_probe_bindings_2000948_v1.py', 'readonly_scene_metadata_v1.py',
        'profiles/scene_resource_bindings_2000948.json', 'profiles/observer_modes_2000948.json',
    )]]
    map_ref = large.pin(io.GAME/'csgo/maps/de_nuke.vpk')
    code = capture(args+['--fast', '--exact-seek', '--paired-owner-inventory', '--fps-limit', '30'],
                   reader_class=LightProbeReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__), adapter_dependencies=dependencies,
                   task_readers={}, recording_validator=validate)
    if code:
        return code
    native_ref, native = document(selected.out/'result.json')
    io.require(large.pin(map_ref['path']) == map_ref, 'Nuke archive changed during probe')
    samples = []
    for sample in native['samples']:
        tick = sample['actual_paused_console_label']
        io.require(tick == sample['requested_tick'] and sample['console_label_stable'] and
                   sample['owner_inventory_two_pass_equal'], 'Exact paired light-probe label required')
        samples.append(dict(tick=tick, **sample['owned_model_inventory']['light_probe_census']))
    io.require([sample['tick'] for sample in samples] == selected.ticks, 'Expected all requested light-probe labels')
    with (selected.out/'light-probes.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(dict(native=native_ref, demo=native['demo'], map=map_ref, samples=samples, frames_saved=0), stream, indent=2)
        stream.write('\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
