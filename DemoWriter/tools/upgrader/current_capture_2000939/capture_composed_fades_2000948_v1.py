"""Measure the composed grounded fades with the same cadence as the component tests."""

import argparse
import json
import math
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_report_io_v1 import document
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity


def bound_probe(composition_ref, composition, plan_paths, component_pawn, *, parent=False):
    components = {(part['pawn'],part['window'][0]):part for part in composition['components']}
    batch = composition['schema'] == 'grounded-fade-cohort.v1'
    verified = (composition['retained_frames_byte_exact'] and composition['checks']['parent_outside_windows_byte_exact']
                if batch else composition['schema'] == 'composed-grounded-fades.v1' and
                composition['checks']['component_frames_byte_exact'] and
                composition['checks']['parent_frames_outside_components_byte_exact'])
    io.require(verified and len(components) == len(composition['components']),
               'Audited composition with distinct pawn and start pairs required')
    references = [document(path) for path in plan_paths]
    selected = {(p['pawn'],p['first']) for _,p in references}
    io.require(bool(selected) and len(selected) == len(references) and selected <= components.keys() and
               (component_pawn is None or len(references) == 1 and references[0][1]['pawn'] == component_pawn) and
               (batch or component_pawn is not None or selected == components.keys()) and
               (not parent or batch and component_pawn is None) and
               all(p['schema'] == 'source-clock-carry-playback-plan.v1' and p['paired_held_state'] and
                   p['parent'] == composition['parent'] and p['source'] == composition['original'] and
                   [p['first'], p['stop']] == components[p['pawn'],p['first']]['window'] and
                   p['point']['pawn_wire_handle'] == (p['pawn'] | (components[p['pawn'],p['first']]['serial'] << 14))
                   for _, p in references), 'Exact source pawn and phase window required')
    prior_ref, prior = document(references[0][1]['prior']['path'])
    io.require(prior['candidate'] == composition['parent'] and
               all(p['prior'] == prior_ref for _, p in references), 'One verified parent roster required')
    cases = sorted((p['point'] for _, p in references), key=lambda point: point['start'])
    ticks = [point['start'] for point in cases]
    io.require(len(ticks) == len(set(ticks)) and not set(ticks) & {p['tick'] for p in prior['points']},
               'Unambiguous source probe starts required')
    points = sorted([*prior['points'], *cases], key=lambda point: (point['tick'], point['pawn']))
    groups = len({(p['weapon_class'], p['subclass']) for p in points})
    demo = composition['parent'] if parent else composition['candidate']
    if component_pawn is not None:
        demo = components[next(iter(selected))]['candidate']
    return (dict(prior, points=points, covered_groups=groups, source_class_subclass_groups=groups,
                 candidate=demo, composition=composition_ref, source_cases=[ref for ref, _ in references]),
            cases, prior_ref)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--composition', type=Path, required=True)
    parser.add_argument('--plan', type=Path, action='append', required=True)
    parser.add_argument('--component-pawn', type=int, help='Measure a retained component under the same cadence')
    parser.add_argument('--parent',action='store_true',help='Observe the untouched parent for the selected cohort windows')
    parser.add_argument('--probe', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    composition_ref, composition = document(args.composition)
    probe, cases, prior = bound_probe(composition_ref, composition, args.plan, args.component_pawn,parent=args.parent)
    io.ordinary_path(args.probe.parent, (io.SCRATCH,))
    if args.probe.exists():
        io.require(document(args.probe)[1] == probe, 'Existing composition probe differs')
    else:
        with args.probe.open('x', encoding='utf8') as stream:
            json.dump(probe, stream, indent=2, allow_nan=False)
            stream.write('\n')
    durations = {p['tick']:max(3.6,math.ceil((p['end']-p['start']+16)*10/32)/10) for p in cases}
    seconds = max(durations.values())
    scripts = Path(__file__).parent
    deps = [
        args.composition, args.probe, Path(prior['path']), *args.plan,
        scripts / 'normal_step_preroll_2000946_v2.py',
        scripts / 'readonly_scene_owner_2000948_v1.py',
        scripts / 'owned_demo_prediction_2000947_v1.py',
        scripts / 'weapon_probe_schedule_2000943_v1.py',
        scripts.parent / 'readonly_pose_metrics_v1.py',
        scripts.parent / 'exact_seek_console_barrier_v1.py',
        scripts.parent / 'profiles/weapon_identity_2000948.json',
        scripts.parent / 'profiles/observer_modes_2000948.json',
    ]
    return capture(
        ['--source-weapon-plan', str(args.probe), '--probe-ticks', *(str(p['start']) for p in cases),
         '--opening-tick', '0', '--fast', '--exact-seek', '--seek-timescale', '.01',
         '--weapon-identity', '--paired-owner-inventory', '--observer-modes', '3', '--fps-limit', '30',
         '--label-boundaries', '--gait-joints', '--run-timescale', '.125', '--fixed-frame-time', '.0078125',
         '--fixed-frame-time-during-run', '--observer-preroll-ticks', '2',
         '--run-sample-limit', '1500', '--run-seconds', str(seconds), '--out', str(args.out)],
        reader_class=OwnedReader, observer_validator=validate_observer_modes, capture_family='2000948',
        adapter_source=Path(__file__), adapter_dependencies=deps, task_readers={'identity': weapon_identity},
        console_control=Control(1), exact_seek_waiter=wait_exact_seek, preroll_runner=advance_followed,
        run_seconds_by_tick=durations if composition['schema'] == 'grounded-fade-cohort.v1' else None)


if __name__ == '__main__':
    raise SystemExit(main())
