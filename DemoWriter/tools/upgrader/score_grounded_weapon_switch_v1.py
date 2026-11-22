"""Measure a grounded gait repair across a source-confirmed held switch."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_composed_fades_v1 import differences
from .score_r22_network_contact_v1 import paired_run
from .score_relaxed_phase_batch_v1 import ANGLE_ROUNDOFF, ATTACHMENT_ALLOWANCE, JOINT_ALLOWANCE, SWITCH_FRACTION
from .score_source_clock_carry_v1 import summary


def native_rows(path, demo, plan, plan_ref, base_probe, *, edit_ref=None):
    ref, run = paired_run(path, demo, 1)
    probe_ref, probe = document(run['weapon_probe_plan']['path'])
    point, switch = plan['point'], plan['weapon_switch']
    io.require(probe_ref == run['weapon_probe_plan'] and run['source_plan_unchanged']
               and point in probe['points'] and probe['candidate'] == demo,
               'Exact native weapon-switch observer plan required')
    if edit_ref:
        io.require(probe['carry'] == edit_ref and probe['paired_plan'] == plan_ref and
                   probe['source_probe'] == base_probe, 'Candidate probe must bind the matching parent and edit')
    else:
        io.require(probe_ref == base_probe, 'Untouched parent probe differs')
    window, = run['running_windows']
    pause, = run['samples']
    actor, = pause['actors']
    identity = actor['native_weapon_identity']['values']
    frame_time = window['frame_time_control']
    io.require(window['paused_start_label'] == pause['actual_paused_console_label'] == point['start'] and
               pause['console_label_stable'] and pause['observer_target_bracketed'] and
               actor['source_wire_handle'] == point['pawn_wire_handle'] and
               actor['active_weapon_wire_handle'] == point['handle'] and
               identity['m_iItemDefinitionIndex'] == point['expected_item'] and identity['m_nSubclassID'] == point['subclass']
               and frame_time['requested'] == frame_time['actual'] == .0078125 and frame_time['restored']
               and window['timescale'] == .125 and window['paused_end_clock_matches_console']
               and not window['sample_limit_reached'], 'Exact start, source identity and fixed cadence required')
    grouped = defaultdict(list)
    labels = range(point['start'] + 2, point['end'] + 1)
    for row in window['rows']:
        if row['demo_label'] in labels:
            grouped[row['demo_label']].append(row)
    accepted, omissions = {}, {}
    for tick in labels:
        frames = grouped.get(tick, [])
        expected = point['handle'] if tick < switch['tick'] else switch['weapon']
        if len(frames) != 2 or frames[1]['client_frame'] != frames[0]['client_frame']+1:
            omissions[tick] = 'missing consecutive frames'
            continue
        row = frames[0]
        boundary = row.get('label_boundary', {})
        if any(not frame['observer_target_bracketed'] or frame['pawn_wire_handle'] != point['pawn_wire_handle']
               or frame['active_weapon_wire_handle'] != expected for frame in frames):
            omissions[tick] = 'source pawn or weapon not observed'
        elif boundary.get('previous_demo_label') != tick-1 or not boundary.get('previous_pawn_lifetime_and_model_match'):
            omissions[tick] = 'missing consecutive pawn boundary'
        elif not all(frame['weapon_model'] == row['weapon_model'] for frame in frames):
            omissions[tick] = 'weapon model unsettled'
        else:
            accepted[tick] = row
    return ref, accepted, omissions


def score(plan, before, after):
    labels = sorted(before.keys() & after.keys())
    io.require(all(all(before[t][k] == after[t][k] for k in ('weapon_model', 'pawn_model', 'bone_order_sha256'))
                   for t in labels), 'Paired weapon model or rig changed')
    first, stop = plan['first'], plan['stop']
    switch = plan['weapon_switch']['tick']
    stages = {}
    for name, a, b in (('entry', first, first+1), ('carry', first+2, stop-2),
                        ('weapon_switch', switch-1, switch+2), ('rejoin', stop-1, stop+2)):
        observed = [t for t in labels if a <= t <= b]
        io.require(observed, 'No matched pose boundaries in ' + name)
        stages[name] = dict(observed=observed, missing=sorted(set(range(a,b+1))-set(observed)),
                            parent=summary([before[t]['label_boundary']['root_relative_max_joint_step'] for t in observed]),
                            candidate=summary([after[t]['label_boundary']['root_relative_max_joint_step'] for t in observed]))
    entry, carry, rejoin = (stages[name] for name in ('entry', 'carry', 'rejoin'))
    attachment = {}
    for name, ticks in (('outgoing', [t for t in labels if t < switch]),
                        ('incoming', [t for t in labels if t >= switch])):
        io.require(ticks, 'Both active generations must be measured')
        attachment[name] = {key: dict(parent_peak=max(before[t][key] for t in ticks),
                                      candidate_peak=max(after[t][key] for t in ticks),
                                      max_delta=max(abs(after[t][key]-before[t][key]) for t in ticks))
                            for key in ('weapon_root_to_pawn_wpn_distance', 'weapon_root_to_pawn_wpn_angle_degrees')}
    post = [t for t in labels if t >= stop+4]
    restore = differences({t:before[t] for t in post}, {t:after[t] for t in post}) if post else None
    checks = dict(full_coverage=len(labels) == plan['point']['end']-plan['point']['start']-1,
                  switch=entry['candidate']['peak'] <= SWITCH_FRACTION*entry['parent']['peak'],
                  carry_p95=carry['candidate']['p95'] <= carry['parent']['p95']+JOINT_ALLOWANCE,
                  carry_peak=carry['candidate']['peak'] <= carry['parent']['peak']+JOINT_ALLOWANCE,
                  rejoin_peak=rejoin['candidate']['peak'] <= rejoin['parent']['peak']+JOINT_ALLOWANCE,
                  same_world_root=all(before[t]['pawn_root'] == after[t]['pawn_root'] for t in labels),
                  attachment=all(r['candidate_peak'] <= r['parent_peak']+ATTACHMENT_ALLOWANCE
                                 for metrics in attachment.values() for r in metrics.values()),
                  after_rejoin=restore is not None and
                  not (set(restore['mismatch_counts'])-restore['angular_maxima'].keys()) and
                  all(r['max_delta_degrees'] <= ANGLE_ROUNDOFF for r in restore['angular_maxima'].values()))
    return dict(labels=len(labels), stages=stages, attachment=attachment, after_rejoin=restore,
                checks=checks, passes_paired_screen=all(checks.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'edit', 'base', 'variant', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    plan_ref, plan = document(args.plan)
    edit_ref, edit = document(args.edit)
    base_probe, _ = document(args.plan.with_name('base-probe.json'))
    io.require(plan['weapon_switch']['edit'] == edit_ref and edit['parent'] == plan['parent'],
               'Exact source-confirmed edit required')
    before_ref, before, before_omissions = native_rows(args.base, edit['parent'], plan, plan_ref, base_probe)
    after_ref, after, after_omissions = native_rows(args.variant, edit['candidate'], plan, plan_ref, base_probe,
                                                    edit_ref=edit_ref)
    result = dict(schema='grounded-weapon-switch-native-comparison.v1', producer=io.pin(__file__),
                  plan=plan_ref, edit=edit_ref, parent=before_ref, candidate=after_ref,
                  parent_omissions=before_omissions, candidate_omissions=after_omissions, promoted=False,
                  **score(plan, before, after))
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), labels=result['labels'], checks=result['checks'])))


if __name__ == '__main__':
    main()
