"""Plan exact native draw probes from a public upgrade's original held transitions."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import timeline
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .timing_signal_deltas_v1 import expand_signals


def rows_at(trace, signals, pawn, labels):
    actor, = [row for row in signals['actors'] if row['actor']['pawn'] == pawn]
    built, = [row for row in trace['actors'] if row['actor'] == actor['actor']]
    state_ref, state = document(actor['signals']['path'])
    recipe_ref, recipes = document(built['trace']['path'])
    io.require((state_ref, recipe_ref) == (actor['signals'], built['trace']) and
               state['actor'] == actor['actor'], 'Exact source actor traces required')
    ticks = signals['observed_ticks']
    states = {row['tick']: row for row in expand_signals(state['changes'], ticks) if row['tick'] in labels}
    timing = {row['tick']: row for row in timeline(recipes, ticks) if row['tick'] in labels}
    io.require(states.keys() == timing.keys() == set(labels), 'All draw labels must be published by the original')
    return actor['actor'], states, timing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('upgrade', 'plan', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--switch', required=True, nargs=2, type=int, action='append', metavar=('PAWN', 'LABEL'))
    parser.add_argument('--ages', required=True, type=int, nargs='+')
    args = parser.parse_args(argv)
    io.require(args.ages == sorted(set(args.ages)) and args.ages[0] == 0 and args.ages[-1] <= 128,
               'Ordered unique draw ages from the switch through at most 128 ticks required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    upgrade_ref, upgrade = document(args.upgrade)
    plan_ref, plan = document(args.plan)
    trace_ref, trace = document(upgrade['timing_trace']['path'])
    signals_ref, signals = document(trace['signals']['path'])
    io.require(upgrade['status'] == 'OFFLINE_CHECKED_CANDIDATE' and
               trace_ref == upgrade['timing_trace'] and signals_ref == trace['signals'] and
               plan['schema'] == 'source-derived-native-weapon-probe-windows.v1' and
               plan['selection'] == 'all_source_points' and plan['candidate'] == upgrade['output'] and
               plan['source'] == upgrade['source'] == trace['source'] == signals['source'],
               'Exact public source, timing and held-weapon plan required')
    template = {(p['weapon_class'], p['subclass']): p for p in plan['points']}
    selected = {}
    cases = []
    for pawn, edge in args.switch:
        labels = [edge+age for age in args.ages]
        io.require(not (set(labels) & selected.keys()), 'Draw cases need unambiguous native sample labels')
        actor, states, timing = rows_at(trace, signals, pawn, [edge-1, *labels])
        before, new = states[edge-1], states[edge]
        old_handle, handle = before['handle'], new['handle']
        io.require(old_handle != handle and before['weapon'] and new['weapon'] and
                   timing[edge]['outgoing_handle'] == old_handle,
                   'Expected a compiled two-weapon switch on the original edge')
        item = new['weapon']['m_iItemDefinitionIndex']
        subclass = new['weapon']['m_nSubclassID']
        weapon_class = signals['weapon_generations'][str(handle)]['class_name']
        io.require((weapon_class, subclass) in template, 'Draw incoming weapon is outside the held plan')
        point = template[weapon_class, subclass]
        cases.append(dict(pawn=pawn, edge=edge, labels=labels, item=item, handle=handle,
                          outgoing_item=before['weapon']['m_iItemDefinitionIndex'], outgoing_handle=old_handle,
                          timing=[timing[t] for t in labels]))
        for tick in labels:
            state, recipe = states[tick], timing[tick]
            io.require(state['handle'] == recipe['handle'] == handle and
                       state['weapon']['m_iItemDefinitionIndex'] == item and state['weapon']['m_nSubclassID'] == subclass and
                       state['pawn']['m_hActiveWeapon'] == handle and 0 < state['pawn']['m_iHealth'] <= 100 and
                       state['pawn']['m_lifeState'] == 0 and recipe['status'] == 'built_pending_native',
                       f'Living held item and compiled timing must agree at {tick}')
            snapshot = {key:state['pawn'][key] for key in ('m_iHealth','m_lifeState','m_hActiveWeapon')}
            selected[tick] = dict(point, pawn=pawn, pawn_wire_handle=actor['pawn_wire'], player=actor['player'],
                                  tick=tick, start=edge, end=labels[-1], handle=handle,
                                  source_snapshot=snapshot, candidate_snapshot=snapshot)
    points = sorted([p for p in plan['points'] if p['tick'] not in selected]+list(selected.values()),
                    key=lambda p:p['tick'])
    last_tick = plan['source_last_packet_label']
    thirds = {min(2, p['tick']*3//(last_tick+1)) for p in points}
    io.require(len(points) <= 192 and thirds == set(plan['planned_match_thirds']) and
               {(p['weapon_class'], p['subclass']) for p in points} == template.keys() and
               {p['pawn'] for p in points} == set(plan['planned_pawns']) and
               all(pin_demo(ref['path']) == ref for ref in (plan['source'], plan['candidate'])),
               'Draw points must preserve the complete held plan coverage and inputs')
    print(dump(args.out, dict(plan, points=points, prior_plan=plan_ref, upgrade=upgrade_ref,
                              timing_trace=trace_ref, draw_ages=args.ages, draw_cases=cases)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
