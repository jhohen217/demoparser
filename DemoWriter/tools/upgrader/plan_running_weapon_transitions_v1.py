"""Plan continuous native observations around recorded weapon-handle edges."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .apply_bounded_timing_timeline_v1 import retire
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.weapon_probe_schedule_2000943_v1 import select_points, source_plan_roster
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import actual_clocks, serializer_paths
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index, scalar


LEAD, TAIL = 12, 32
PAWN_FIELDS = ('m_iHealth', 'm_lifeState', 'm_fFlags', 'm_hActiveWeapon')


def target(value):
    try:
        pawn, label = map(int, value.split(':'))
    except ValueError as error:
        raise argparse.ArgumentTypeError('Expected PAWN:LABEL') from error
    if not 0 < pawn < 16383 or label < LEAD+2:
        raise argparse.ArgumentTypeError('Expected a recorded pawn and switch label')
    return pawn, label


def source_weapon(hold):
    generation = hold['weapon_generation']
    observed = hold['observations'][0]
    handle = hold['handle']
    io.require(generation and observed['handle'] == handle and
               (generation['serial'] << 14 | generation['entity']) == handle and
               observed['weapon_class'] == generation['class_name'], 'Exact source weapon generation required')
    return dict(handle=handle, weapon_class=generation['class_name'], subclass=int(observed['subclass_id']),
                start=hold['start'], end=hold['end'])


def window_holds(roster, source_holds, clocks, switches):
    for pawn, switch in switches:
        start, end = switch-LEAD, switch+TAIL
        io.require(pawn in roster and all(label in clocks and not clocks[label]['checkpoint']
                                           for label in range(start, end+1)), 'Continuous ordinary source window required')
        holds = [source_weapon(hold) for hold in source_holds if hold['pawn_wire'] == roster[pawn]
                 and hold['start'] <= end and hold['end'] >= start]
        selected = {}
        for hold in holds:
            for label in range(max(start, hold['start']), min(end, hold['end'])+1):
                io.require(label not in selected, 'Source holds overlap')
                selected[label] = hold['handle']
        io.require(set(selected) == set(range(start, end+1)) and selected[switch-1] != selected[switch],
                   'Source holds must cover the requested edge and complete window')
        edges = [dict(label=label, outgoing=selected[label-1], incoming=selected[label])
                 for label in range(start+1, end+1) if selected[label-1] != selected[label]]
        yield dict(pawn=pawn, pawn_wire=roster[pawn], selected_switch=switch, start=start, end=end,
                   holds=holds, edges=edges), selected


def pawn_states(tools, schema_reader, demo, wanted, query):
    classes, _ = class_and_packet_index(demo['path'])
    paths = serializer_paths(schema_reader['path'], demo['path'], 'CCSPlayerPawn', PAWN_FIELDS)
    io.require(paths.keys() == set(PAWN_FIELDS), 'Complete typed source and candidate pawn fields required')
    inverse = {tuple(path): name for name, path in paths.items()}
    query.write_text(json.dumps(dict(queries=[dict(tick=label, entity_id=handle & 16383,
        serial=handle >> 14, class_id=classes['CCSPlayerPawn'], field_paths=list(paths.values()))
        for label, handle in sorted(wanted)])), encoding='utf8')
    output = subprocess.check_output([str(tools.tool('audit-entity-fields')), demo['path'], str(query)], timeout=180)
    states = defaultdict(dict)
    for row in json.loads(output):
        handle = row['entity_id'] | row['serial'] << 14
        key, name = (row['tick'], handle), inverse[tuple(row['field_path'])]
        io.require(key in wanted and name not in states[key], 'Ambiguous or unexpected physical pawn observation')
        states[key][name] = scalar(row['value'])
    io.require(states.keys() == wanted and all(row.keys() == set(PAWN_FIELDS) for row in states.values()),
               'Every planned source and candidate pawn observation must resolve')
    return states


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--held-plan', type=Path, required=True)
    parser.add_argument('--intents', type=Path, required=True)
    parser.add_argument('--switch', type=target, nargs='+', required=True, metavar='PAWN:LABEL')
    parser.add_argument('--out', type=Path, required=True)
    a = parser.parse_args(argv)
    fresh_directory(a.out)
    held_ref, held = document(a.held_plan)
    intent_ref, intents = document(a.intents)
    roster, maximum = source_plan_roster(held)
    source, candidate = held['source'], held['candidate']
    points = select_points(held, candidate, roster, maximum_tick=maximum)
    io.require(intents['source'] == source and intents['source_unchanged'] and not intents['candidate'] and
               pin_demo(candidate['path']) == candidate and 1 <= len(a.switch) <= 8 and
               len(set(a.switch)) == len(a.switch), 'Source-only intents and unique bounded switches required')
    _, clocks, _ = actual_clocks(Path(source['path']))
    windows = list(window_holds(roster, intents['hold_intervals'], clocks, a.switch))
    wanted = {(label, window['pawn_wire']) for window, selected in windows for label in selected}
    tools = Toolset()
    reader = intents['extra_tools']['schema_reader']
    io.require(io.pin(reader['path']) == reader, 'Reviewed source schema reader changed')
    a.out.mkdir()
    with TemporaryDirectory(prefix='transition-queries-', dir=a.out) as tmp:
        query = Path(tmp)/'pawn.json'
        try:
            old = pawn_states(tools, reader, source, wanted, query)
            new = pawn_states(tools, reader, candidate, wanted, query)
        finally:
            if query.exists():
                retire(query, Path(tmp))
    io.require(old == new, 'Candidate changed source pawn state within a transition window')
    names = {row['pawn']: row['player'] for row in held['roster']}
    starts = []
    for window, selected in windows:
        handle = window['pawn_wire']
        io.require(all(old[label, handle]['m_hActiveWeapon'] == weapon and old[label, handle]['m_lifeState'] == 0
                       and 0 < old[label, handle]['m_iHealth'] <= 100 for label, weapon in selected.items()),
                   'Living pawn and expected held weapon must match every recorded label')
        tick, pawn = window['start'], window['pawn']
        hold, = [hold for hold in window['holds'] if hold['start'] <= tick <= hold['end']]
        state = old[tick, handle]
        starts.append(dict(hold, tick=tick, pawn=pawn, player=names[pawn], pawn_wire_handle=handle,
                           source_snapshot=state, candidate_snapshot=state))
    tools.check_unchanged()
    io.require(all(pin_demo(ref['path']) == ref for ref in (source, candidate)) and
               io.pin(a.held_plan) == held_ref and io.pin(a.intents) == intent_ref,
               'Transition plan source changed')
    result = dict(held, producer=io.pin(__file__), held_probe_plan=held_ref, source_intents=intent_ref,
                  points=points+starts, running_starts=[row['tick'] for row in starts],
                  transition_windows=[window for window, _ in windows], typed_pawn_observations=len(wanted))
    select_points(result, candidate, roster, maximum_tick=maximum)
    (a.out/'plan.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
    print(json.dumps(dict(windows=result['running_starts'], typed_pawn_observations=len(wanted))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
