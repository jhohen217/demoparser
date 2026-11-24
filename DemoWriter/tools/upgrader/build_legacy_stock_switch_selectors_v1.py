"""Derive prediction-side selection edits for source-built stock inspect switches."""
import argparse
import mmap
from pathlib import Path
import subprocess

from . import build_legacy_weapon_selection_diagnostic_v1 as selections
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, payload, wire
from .numeric_report_io_v1 import document


POSE_MARGIN = 0.2


def family(case):
    return case['item'], case['incoming_class']


def clear_cases(plan):
    return [row for row in plan['rows'] if row['pending_reason'] is None and row['mode'] == 'switch']


def bound_cases(rows, edges, allowed):
    """Join exact source generations before considering the prediction selector."""
    chosen = {}
    for row in rows:
        if family(row) not in allowed:
            continue
        tick, pawn = row['stop'], row['pawn']
        edge = edges.get(tick, {}).get(pawn)
        require(edge is not None and edge['incoming'] == row['incoming_handle'] and not edge['plant'],
                f'Exact source switch generation required at {tick} for pawn {pawn}')
        at_tick = chosen.setdefault(tick, {})
        require(pawn not in at_tick, 'Duplicate source switch case')
        at_tick[pawn] = edge
    return chosen


def checked_families(rows, reference, comparison):
    """Keep only families with an exact native switch and comparable pose."""
    require(comparison['schema'] == 'independent-switch-select-native-comparison.v1',
            'Matched continuous selector comparison required')
    edited = {(row['label'],row['pawn_wire']): row for row in reference['edited_selections']}
    result = set()
    for window in comparison['windows'].values():
        before, after = window['parent'],window['candidate']
        edge = after['edge']
        tick = edge['source_tick']
        pawn = reference['pawn']
        [case] = [r for r in rows if r['stop'] == tick and r['pawn'] == pawn]
        edit = edited.pop((tick,pawn))
        require(edge['action'] == 'switch' and edge['expected_handle'] == edit['incoming'] == case['incoming_handle']
                and before['edge']['first_offset'] < -1
                and edge['first_observed'] == edge['first_full_label'] == tick
                and not edge['incomplete_labels_after_first_through_source_plus5']
                and before['labels'] == after['labels'] >= 16
                and before['predictable'] > 0 and after['predictable'] > 0
                and before['rigs_and_models'] == after['rigs_and_models'],
                'Native proof must preserve predicted models and restore the complete switch on its exact label')
        require(all(after[k]['maximum'] <= before[k]['maximum'] + POSE_MARGIN
                    for k in ('world_root_step','root_relative_max_joint_step')),
                'Native pose comparison exceeds the measured compatibility margin')
        result.add(family(case))
    require(result and not edited, 'All reference selector edits require a matched proof')
    return result


def checked_observation(reference, demo):
    ref, observed = document(reference['path'])
    require(ref == reference and observed['demo'] == demo
            and observed['modules']['client.dll']['sha256'] == CLIENT_SHA
            and observed['state'] == 'observations_collected' and not observed['failures']
            and observed['demo_prediction_control']['actual'] == 1
            and observed['demo_prediction_control_restored'] and observed['owned_process_closed']
            and observed['frames_saved'] == observed['process_exit_code'] == 0,
            'Closed numeric playback with normal prediction on the installed client is required')


def check_packet_changes(parent, output, plan, edited):
    """Require the exact source-derived ordinary-packet edits and no other changes."""
    scopes = {edge['label']: {} for group in plan['scopes'] for edge in group['edges']}
    for group in plan['scopes']:
        for edge in group['edges']:
            scopes[edge['label']][group['pawn_wire']] = edge['incoming']
    seen, confirmed = set(), []
    with (Path(parent).open('rb') as a, Path(output).open('rb') as b,
          mmap.mmap(a.fileno(), 0, access=mmap.ACCESS_READ) as old,
          mmap.mmap(b.fileno(), 0, access=mmap.ACCESS_READ) as new):
        for before, after in zip(wire.frames(old), wire.frames(new), strict=True):
            kind, tick = before[1:3]
            require(before[1:3] == after[1:3], 'Packet role or label changed')
            if before[4] == after[4]:
                continue
            require(kind & ~64 == 7 and tick in scopes and tick not in seen,
                    f'Unexpected modified packet at {tick}')
            expected = selections.edit_packet(payload(before),tick,plan['origin'],scopes[tick],confirmed,())
            require(expected == payload(after), f'Complementary network data changed at {tick}')
            seen.add(tick)
    require(seen == scopes.keys() and confirmed == edited, 'Incomplete selector readback')


def prepare(stock_build, reference_build, native_comparison):
    stock_ref, stock = document(stock_build)
    reference_ref, reference = document(reference_build)
    proof_ref, proof = document(native_comparison)
    plan_ref, plan = document(stock['plan']['path'])
    trace_ref, trace = document(stock['timing_trace']['path'])
    signals_ref, signals = document(trace['signals']['path'])
    intent_ref, intents = document(signals['intents']['path'])
    source, parent = stock['source'],stock['output']
    require(reference['schema'] == 'independent-stock-selector-trial.v1'
            and stock_ref == reference['stock_build'] and reference_ref == proof['build']
            and plan_ref == stock['plan'] and trace_ref == stock['timing_trace']
            and signals_ref == trace['signals'] and intent_ref == signals['intents']
            and intents['source'] == source == reference['source'] == plan['source']
            and parent == reference['parent'] and intents['source_unchanged'] and not intents['candidate']
            and not intents['unresolved_hold_generations'], 'Exact stock compilation, source and control chain required')
    checked_observation(proof['parent'],parent)
    checked_observation(proof['candidate'],reference['candidate'])
    cases = clear_cases(plan)
    allowed = checked_families(cases,reference,proof)
    events = event_rows(Path(source['path']))
    require(len(events) == stock['events'], 'Original event count changed')
    scopes = bound_cases(cases,selections.recorded_edges(intents,events),allowed)
    commands = selections.command_witnesses(source,scopes)
    switches,pending = selections.matched_edges(intents['origin'],scopes,commands)
    active = {(e['label'],e['pawn_wire']) for group in switches for e in group['edges']}
    target = {tick:{pawn:edge for pawn,edge in group.items() if (tick,pawn) in active}
              for tick,group in scopes.items()}
    target = {tick:group for tick,group in target.items() if group}
    receiver_commands = selections.command_witnesses(parent,target)
    require(active and active == receiver_commands.keys() and all(receiver_commands[k] == commands[k] for k in active),
            'Every selected original command must survive byte for byte in the receiver')
    report = dict(stock_build=stock_ref,reference_build=reference_ref,native_comparison=proof_ref,
                  source=source,parent=parent,source_intents=intent_ref,origin=intents['origin'],
                  supported_families=sorted(allowed),matched=len(active),pending=pending,scopes=switches)
    return report,events


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ('stock-build','reference-build','native-comparison','out'):
        parser.add_argument('--'+option,type=Path,required=True)
    parser.add_argument('--plan-only',action='store_true',help='Prepare the source-derived schedule without writing a demo')
    args = parser.parse_args(argv)
    out = fresh_directory(args.out)
    plan, events = prepare(args.stock_build,args.reference_build,args.native_comparison)
    out.mkdir()
    plan_ref = dump(out/'plan.json',plan)
    if args.plan_only:
        print(plan_ref)
        return 0
    data, edited, skipped = selections.build(read_demo(plan['parent']['path']),plan['origin'],plan['scopes'])
    require(not skipped and len(edited) == plan['matched'] and all('selector' in row for row in edited),
            'Every matched source selector must be the only field changed')
    output = out/'candidate.dem'
    with output.open('xb') as stream:
        stream.write(data)
    del data
    check_packet_changes(plan['parent']['path'],output,plan,edited)
    require(events == event_rows(output) == event_rows(Path(plan['parent']['path'])),
            'Original event sequence changed')
    tools = Toolset()
    for command in (['verify'],['roundtrip','--limit','100000000','--include-full-packets']):
        log = subprocess.check_output([str(tools.tool('demo-writer')),*command,str(output)],
                                      encoding='utf8',timeout=600)
        (out/(command[0]+'.log')).write_text(log,encoding='utf8')
    tools.check_unchanged()
    print(dump(out/'build.json',dict(schema='legacy-stock-selector-candidate.v1',producer=pin(__file__),plan=plan_ref,
        source=plan['source'],parent=plan['parent'],candidate=pin_demo(output),source_events=len(events),
        edited_selections=edited,frames_saved=0,native_qualified=False,conversion_qualified=False,promoted=False)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
