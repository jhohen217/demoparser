"""Record stock AWP motion around a source-observed lateral braking boundary."""

import argparse
import math
from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..installed_item_models_v1 import weapon_controls
from ..numeric_report_io_v1 import document
from ..score_r22_network_contact_v1 import label_rows, paired_run
from .capture_mp9_native_control_2000943_v1 import main as record
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader


def source_target(path):
    trace_ref, trace = document(path)
    comparison_ref, comparison = document(trace['comparison']['path'])
    plan_ref, plan = document(comparison['plan']['path'])
    label = trace['largest_named_joint_step_label']
    before, after = (next(row for row in trace['rows'] if row['native_label'] == t)
                     for t in (label - 1, label))
    io.require(trace['schema'] == 'awp-locomotion-outlier-trace.v1' and
               trace['comparison'] == comparison_ref and plan_ref == comparison['plan'] and
               trace['source'] == plan['source'] and trace['converted'] == plan['parent'] and
               plan['point']['weapon_class'] == 'CWeaponAWP' and
               before['source_body_yaw'] == after['source_body_yaw'] and
               before['source_eye'] == after['source_eye'] and
               before['flags'] & after['flags'] & 1 and
               not (before['walking'] or after['walking']), 'Exact grounded AWP braking trace required')
    vx, vy = before['source_xy_velocity']
    ox, oy = after['source_xy_velocity']
    io.require(150 <= vx <= 205 and 0 < vy < 80 and abs(ox) < 2 and 25 < oy < 65,
               'Control requires an observed positive-X approach and lateral exit')
    result_ref, result = paired_run(comparison['baseline']['path'], plan['parent'], 1)
    io.require(result_ref == comparison['baseline'], 'Exact baseline observation required')
    window, = result['running_windows']
    point = plan['point']
    rows = label_rows(window, {label}, point['pawn_wire_handle'], point['handle'])
    match = rows[label]
    team_for_model = {'agents/models/ctm_sas/ctm_sas.vmdl': 3, 'agents/models/tm_phoenix/tm_phoenix.vmdl': 2}
    io.require(match['pawn_model'] in team_for_model, 'Known stock pawn rig required')
    return dict(trace=trace_ref, label=label, root=match['pawn_root'], pawn_model=match['pawn_model'],
                bone_order_sha256=match['bone_order_sha256'], team=team_for_model[match['pawn_model']],
                pre_velocity=[vx, vy], post_velocity=[ox, oy],
                eye=after['source_eye'], body_yaw=after['source_body_yaw'])


def control(target, *, fixed_view, contact_phase_sweep, sweep_left_ticks):
    awp, = weapon_controls(['awp'])['weapons']

    def run(observer, send, read, report, save):
        owner = report['local_player']
        io.require(report['recording_kind'] == 'sourcetv' and observer.modules['client.dll']['sha256'] == CLIENT_SHA,
                   'Exact current owned SourceTV control required')
        anchor = target['root']
        pitch, yaw = target['eye']
        heading = math.atan2(target['pre_velocity'][1], target['pre_velocity'][0])
        approach_yaw = math.degrees(heading) - 180
        observations = []
        report['awp_braking_target'] = target
        report['awp_braking_cases'] = observations
        cached = observer.actor_once(owner['pawn_index'], owner['pawn_wire_handle'])
        io.require(cached['weapon']['model_name'] == awp['model'] and
                   cached['pawn']['model_name'] == target['pawn_model'] and
                   cached['pawn']['bone_order_sha256'] == target['bone_order_sha256'],
                   'The local AWP and pawn rig must match the target')

        def probe():
            pose = observer.fast_actor(cached)
            return dict(tick=pose['raw_clock']['tick_candidate'], root=pose['pawn']['scene_origin'],
                        handle=pose['active_weapon_wire_handle'])

        for index, lead in enumerate((4, 7, 10, 13, 5, 8, 11, 14), 1):
            runup = 108 + index * 9
            initial_yaw = yaw if fixed_view else approach_yaw
            left_ticks = (5, 4, 6, 5, 4, 5, 6, 5)[index - 1] if fixed_view else 0
            if contact_phase_sweep:
                # Vary where the first contact falls within the recorded tick.
                runup = 124.125 + (index - 1) * .45
                left_ticks = sweep_left_ticks
            route_heading = heading
            if fixed_view:
                # Blend the two key directions as a start-position estimate.
                # Admission uses recorded movement after the commands run.
                back = math.radians(yaw + 180)
                back_left = math.radians(yaw + 135)
                route_heading = math.atan2((8 - left_ticks) * math.sin(back) + left_ticks * math.sin(back_left),
                                           (8 - left_ticks) * math.cos(back) + left_ticks * math.cos(back_left))
            x = anchor[0] - runup * math.cos(route_heading)
            y = anchor[1] - runup * math.sin(route_heading)
            z = anchor[2] + 2
            case = dict(case=index, lead=lead, runup=runup, released_back=not fixed_view and index > 4,
                        start_requested=[x, y, z], approach_yaw=initial_yaw, left_ticks_per_eight=left_ticks)
            observations.append(case)
            send('-back', '-left')
            read(.60)
            send(f'setpos {x:.6f} {y:.6f} {z:.6f}', f'setang {pitch:g} {initial_yaw:.6f} 0')
            read(.45)
            deadline = time.monotonic() + .5
            while time.monotonic() < deadline:
                try:
                    case['settled'] = probe()
                    break
                except ValueError as error:
                    if str(error) != 'Fast pose/frame changed across paired reads':
                        raise
                read(.01)
            if 'settled' not in case or math.dist(case['settled']['root'][:2], (x, y)) >= 2:
                case['refusal'] = 'Stock route did not settle at its requested start'
                save()
                continue
            send(f'echo CODEX_AWP_BRAKING_CASE_{index}', '+back')
            try:
                deadline = time.monotonic() + 1.65
                if fixed_view:
                    pulse_start = observer.clock()['tick_candidate']
                    left_down = False
                    case['input_transitions'] = []
                    while time.monotonic() < deadline:
                        tick = observer.clock()['tick_candidate']
                        if tick >= pulse_start + 84:
                            break
                        left = (tick - pulse_start) % 8 < left_ticks
                        if left != left_down:
                            send('+left' if left else '-left')
                            case['input_transitions'].append(dict(tick=tick, left=left))
                            left_down = left
                        read(.002)
                else:
                    while time.monotonic() < deadline:
                        try:
                            progress = probe()
                        except ValueError as error:
                            if str(error) != 'Fast pose/frame changed across paired reads':
                                raise
                        else:
                            if progress['root'][0] >= anchor[0] - lead:
                                case['approach'] = progress
                                case['aim_change'] = progress
                                send(f'setang {pitch:g} {yaw:g} 0')
                                if case['released_back']:
                                    send('-back')
                                break
                        read(.003)
                    read(.40)
            finally:
                send('-back', '-left')
            read(.16)
            case['finish_clock'] = observer.clock()['tick_candidate']
            if not fixed_view and 'approach' not in case:
                case['refusal'] = 'Stock route did not reach its requested aim threshold'
            save()
        io.require(io.pin(target['trace']['path']) == target['trace'], 'Source target trace changed')
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--trace', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--describe', action='store_true')
    parser.add_argument('--fixed-view', action='store_true', help='Use a held view and alternating back-left input')
    parser.add_argument('--contact-phase-sweep', action='store_true',
                        help='Vary runup distance with the same held view and input duty')
    parser.add_argument('--left-ticks', type=int, choices=(4, 5, 6), default=4,
                        help='Number of left input ticks in each eight-tick phase-sweep cycle')
    args = parser.parse_args()
    io.require(not args.contact_phase_sweep or args.fixed_view, 'Contact phase sweep requires a held view')
    target = source_target(args.trace)
    if args.describe:
        print(target)
        return 0
    return record(['--out', str(args.out), '--weapons', 'awp', '--team', str(target['team'])],
                  reader_class=OwnedReader, capture_family='2000948',
                  control_runner=control(target, fixed_view=args.fixed_view,
                                         contact_phase_sweep=args.contact_phase_sweep,
                                         sweep_left_ticks=args.left_ticks), adapter_source=Path(__file__))


if __name__ == '__main__':
    raise SystemExit(main())
