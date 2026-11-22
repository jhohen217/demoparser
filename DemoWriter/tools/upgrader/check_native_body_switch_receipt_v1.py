"""Bind retained native observations to the final reapplied weapon switch."""

from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939 import capture_source_clock_carry_2000948_v1 as capture
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .numeric_report_io_v1 import document
from .score_grounded_weapon_switch_v1 import native_rows, score


def same_bytes(left, right):
    return (left['sha256'], left['bytes']) == (right['sha256'], right['bytes'])


def checked_body_switch(output, applied, paths):
    io.require(applied['output'] == output and paths, 'Final weapon-switch output and observations required')
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == CLIENT_SHA, 'Native body observations target a different installed CS2 client')
    producer = io.pin(capture.__file__)
    scoring = io.pin(score.__code__.co_filename)
    scope = None
    observations = []
    candidate_runs = set()
    for path in paths:
        report_ref, report = document(path)
        io.require(report['schema'] == 'reapplied-grounded-weapon-switch-native-comparison.v1'
                   and report['producer'] == producer and report['scoring'] == scoring
                   and report['promoted'] is False and same_bytes(report['output'], output),
                   'Reviewed native body comparison must target the final demo bytes')
        edit_ref, edit, observed = capture.switch_edit(Path(report['reapplication']['path']))
        io.require(edit_ref == report['reapplication'] and observed and edit['candidate'] == report['output']
                   and same_bytes(observed['input'], applied['input'])
                   and all(observed[key] == applied[key] for key in (
                       'source', 'build', 'native', 'schedule', 'changed_frames', 'frame_count', 'events_preserved')),
                   'Native body comparison used a different weapon-switch repair')
        plan_path = Path(report['plan']['path'])
        plan_ref, plan = document(plan_path)
        probe_ref, _ = document(plan_path.with_name('base-probe.json'))
        io.require(plan_ref == report['plan'] and plan['weapon_switch']['edit'] == edit_ref
                   and plan['parent'] == edit['parent'] and plan['source'] == applied['source'],
                   'Native body plan must bind the observed reapplication and its source')
        point, switch = plan['point'], plan['weapon_switch']
        trial_scope = dict(pawn=point['pawn'], outgoing_item=point['expected_item'],
                           incoming_item=switch['expected_identity']['m_iItemDefinitionIndex'],
                           first_label=point['start']+2, last_label=point['end'], switch_label=switch['tick'],
                           repair_first=plan['first'], repair_stop=plan['stop'])
        io.require(scope is None or scope == trial_scope, 'Native comparisons cover different transitions')
        scope = trial_scope
        before_ref, before, before_omissions = native_rows(
            Path(report['parent']['path']), edit['parent'], plan, plan_ref, probe_ref)
        after_ref, after, after_omissions = native_rows(
            Path(report['candidate']['path']), edit['candidate'], plan, plan_ref, probe_ref, edit_ref=edit_ref)
        io.require(before_ref == report['parent'] and after_ref == report['candidate']
                   and after_ref['sha256'] not in candidate_runs, 'Exact and distinct native capture receipts required')
        candidate_runs.add(after_ref['sha256'])
        scored = score(plan, before, after)
        root_ticks = [tick for tick in sorted(before.keys() & after.keys())
                      if before[tick]['pawn_root'] != after[tick]['pawn_root']]
        io.require(all(report[key] == value for key, value in scored.items())
                   and report['parent_omissions'] == {str(t): why for t, why in before_omissions.items()}
                   and report['candidate_omissions'] == {str(t): why for t, why in after_omissions.items()}
                   and [root['tick'] for root in report.get('world_root_mismatches', [])] == root_ticks,
                   'Retained native comparison differs from the recomputed measurements')
        observations.append(dict(report=report_ref, plan=plan_ref, parent=before_ref, candidate=after_ref,
                                 labels=scored['labels'], checks=scored['checks'],
                                 world_root_mismatch_ticks=root_ticks, passed=scored['passes_paired_screen']))
    passed = sum(row['passed'] for row in observations)
    status = 'passed' if passed == len(observations) else 'mixed' if passed else 'failed'
    return dict(status=status, demo_sha256=output['sha256'], client=client, scope=scope,
                observations=observations)
