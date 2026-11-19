"""Select each full207-pair control from source history before native poses."""
import argparse
import json
from pathlib import Path
import time

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .source_ground_intents_v1 import load as load_ground
from .select_fresh_source_windows_2000947_v1 import choose


def assess(window, motion, model, expected):
    io.require((window['case'], window['repeat']) == (motion['case'], motion['repeat']),
               'Every original source repetition in order required')
    start = window['start']
    rows = {row['tick']: row for row in motion['rows']}
    reasons = list(window['focus_source_exclusions'])
    if expected == 'landing_recovery':
        first = model.at_packet(start+5)
        age = first.get('landing_age_server_ticks')
        if age is None or not 4 <= age <= 32:
            reasons.append(dict(reason='outside_declared_first_focus_landing_age', age=age))
    for label in range(start+5, start+28):
        io.require(label in rows and label-1 in rows, 'Both source endpoints required for every focus pair')
        a, b = rows[label-1], rows[label]
        contexts = [model.at_packet(endpoint)['context'] for endpoint in (label-1, label)]
        if contexts != [expected, expected]:
            reasons.append(dict(label=label, reason='wrong_or_unqualified_source_ground_context', contexts=contexts))
        am, bm = a['source_motion'], b['source_motion']
        if bm['m_iHealth'] <= 0 or am['m_iHealth'] != bm['m_iHealth']:
            reasons.append(dict(label=label, reason='health_change'))
        if max(am['m_flDuckAmount'], bm['m_flDuckAmount']) > .01:
            reasons.append(dict(label=label, reason='other_stance'))
        if any(row['recorded_weapon']['class_name'] != 'CAK47' or
               row['recorded_weapon']['gameplay_state'] != 11 for row in (a, b)):
            reasons.append(dict(label=label, reason='other_weapon_or_state'))
        if a['recorded_weapon']['active_wire_handle'] != b['recorded_weapon']['active_wire_handle']:
            reasons.append(dict(label=label, reason='weapon_switch'))
    return dict(case=window['case'], repeat=window['repeat'], start=start, end=start+31,
                focus_span=[start+5, start+27], source_ineligibility=reasons)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('mode', choices=('settled', 'landing'))
    for name in ('control', 'forecast', 'motion', 'ground', 'profile', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    cr, control = io.document(args.control)
    fr, forecast = io.document(args.forecast)
    mr, motion = document(args.motion)
    gr, ground = io.document(args.ground)
    pr, plan = io.document(control['planned_weapon_control']['plan']['path'])
    tr, timeline = io.document(forecast['timeline']['path'])
    model, proof = load_ground(args.ground, args.profile)
    expected = 'settled_grounded' if args.mode == 'settled' else 'landing_recovery'
    context_policy = dict(start_draw_age=19, ground_domain='settled_grounded>settled_grounded')
    if args.mode == 'landing':
        context_policy = dict(start_draw_age=23, first_focus_landing_age_range=[4, 32],
                              ground_domain='landing_recovery>landing_recovery')
    io.require(plan['source_selection_context'] == context_policy, 'Exact predeclared source context required')
    io.require(control['owned_process_closed'] and control['process_exit_code'] == 0
               and control['planned_weapon_control']['settings_restored']
               and control['planned_weapon_control']['plan'] == timeline['plan'] == pr
               and timeline['control'] == cr and motion['timeline'] == tr
               and forecast['motion'] == mr and all(d['source'] == control['recorded_demo']
                   for d in (forecast, motion, ground, timeline))
               and proof['original_source'] == control['recorded_demo'],
               'Closed complete exact genuine source/history/forecast proof required')
    selection_policy = plan['independent_selection']
    pool_windows = len(plan['cases'])*plan['repeats']
    io.require(plan['repeats'] in (5, 7) and selection_policy == dict(pool_windows=pool_windows, required_windows=9, per_case_required=3,
               selection='first3source_eligible_in_original_repetition_order_per_case', source_only=True,
               native_bones_used_for_selection=False, focus_offsets=[5, 27], required_pairs=207)
               and len(forecast['windows']) == len(motion['windows']) == pool_windows
               and len(plan['cases']) == 3
               and forecast['start_policy'] == dict(actual_recorded_equip_plus=19 if args.mode == 'settled' else 23,
                                                     labels=32),
               'Exact predeclared complete source pool and207-pair control scope required')
    rows = [assess(window, actual, model, expected)
            for window, actual in zip(forecast['windows'], motion['windows'])]
    selected = choose([c['name'] for c in plan['cases']], rows, 3)
    io.require(len(selected) == 9, 'All nine windows required; insufficient source pools must refuse')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase control source selection required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='ground-context-independent-source-selection.2000947.v1',
                  producer=io.pin(__file__), mode=args.mode, control_recording=cr, source=control['recorded_demo'],
                  plan=pr, forecast=fr, motion=mr, ground_history=gr, source_ground_proof=proof,
                  pool_windows=rows, selected=selected, starts=[r['start'] for r in selected],
                  focus_spans=[r['focus_span'] for r in selected], required_pairs=207,
                  expected_ground_domain=expected+'>'+expected, sealed_at_unix_ns=time.time_ns(),
                  source_only=True, native_pose_outputs_used=False, conversion_qualified=False)
    io.require(all(io.pin(ref['path']) == ref for ref in (cr, fr, mr, gr, pr, tr)),
               'Source selection inputs changed')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), starts=result['starts'], required_pairs=207)))


if __name__ == '__main__':
    main()
