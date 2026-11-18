"""Forecast source contexts before native capture, without changing seam rules.

All planned repetitions remain visible. Counts are source-only and cannot
qualify a native reference or replace observer-time coverage measurements.
"""
import argparse
import bisect
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('timeline', 'motion', 'design', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    tr, timeline = io.document(args.timeline)
    mr, motion = document(args.motion)
    dr, design = io.document(args.design)
    io.require(motion['timeline'] == tr and motion['source'] == timeline['source']
               and pin_demo(motion['source']['path']) == motion['source'],
               'Same unchanged recorded source and motion timeline required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase source forecast required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    rules = design['eligibility']
    windows = []
    counts = collections.Counter()
    io.require(len(timeline['windows']) == len(motion['windows']),
               'Every prescribed source window required')
    for tw, mw in zip(timeline['windows'], motion['windows']):
        io.require((tw['case'], tw['repeat']) == (mw['case'], mw['repeat']),
                   'Original complete repetition ordering required')
        draws = [r for r in tw['transitions'] if not r['opening_observation']
                 and r['class_name'] == rules['weapon_class'] and r['gameplay_state'] == 11]
        io.require(len(draws) == 1, 'Exactly one actual recorded weapon draw required')
        equip = draws[0]['tick']
        start = equip + 19
        selected = [r for r in mw['rows'] if start <= r['tick'] <= start+31]
        io.require([r['tick'] for r in selected] == list(range(start, start+32)),
                   'Complete recorded age19 through50 draw window required')
        local = collections.Counter()
        exclusions = collections.Counter()
        for row in selected:
            state, kin, sm = row['recorded_weapon'], row['source_kinematics'], row['source_motion']
            io.require(state['class_name'] == rules['weapon_class']
                       and state['gameplay_state'] == 11 and state['item'] == draws[0]['item'],
                       'Unchanged actual draw identity/state throughout selected window required')
            if row['tick'] <= start+rules['seek_warmup_labels']:
                exclusions['post_seek_settling_forecast'] += 1
                continue
            if not sm['m_fFlags'] & 1 or sm['m_flDuckAmount'] > rules['standing_duck_maximum']:
                exclusions['other_stance'] += 1
                continue
            angle = kin['movement_relative_body_degrees']
            direction = ('forward' if -45 <= angle < 45 else 'left' if 45 <= angle < 135
                         else 'right' if -135 <= angle < -45 else 'backward')
            group = (f"speed:{bisect.bisect_left(rules['root_step_bins'], kin['planar_step_per_server_tick'])}"
                     f"|eye_step:{bisect.bisect_left(rules['eye_step_bins'], kin['eye_angle_max_step_per_server_tick'])}"
                     f'|direction:{direction}')
            local[group] += 1
        counts.update(local)
        windows.append(dict(case=tw['case'], repeat=tw['repeat'], equip_label=equip,
                            start=start, end=start+31, source_rows=len(selected),
                            source_only_groups=dict(local), forecast_exclusions=dict(exclusions),
                            eye_step_range=[min(r['source_kinematics']['eye_angle_max_step_per_server_tick'] for r in selected),
                                            max(r['source_kinematics']['eye_angle_max_step_per_server_tick'] for r in selected)],
                            relative_body_yaw_range=[min(r['source_kinematics']['movement_relative_body_degrees'] for r in selected),
                                                     max(r['source_kinematics']['movement_relative_body_degrees'] for r in selected)]))
    io.require(io.pin(args.timeline) == tr and io.pin(args.motion) == mr
               and io.pin(args.design) == dr, 'Source forecast inputs changed')
    result = dict(schema='recorded-draw-control-source-coverage.v1', producer=io.pin(__file__),
                  timeline=tr, motion=mr, eligibility_design=dr, source=motion['source'],
                  windows=windows, source_only_groups=dict(counts),
                  start_policy='Every prescribed repetition: actual recorded equip label plus19;32labels.',
                  source_counts_are_not_native_pair_counts=True, all_planned_windows_retained=True,
                  native_reference_qualified=False, calibration_changed=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), starts=[w['start'] for w in windows],
                          source_only_groups=dict(counts))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
