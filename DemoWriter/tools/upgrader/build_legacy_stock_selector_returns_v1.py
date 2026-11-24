"""Restore adjacent stock-knife returns from exact original weapon selections."""
import argparse
from pathlib import Path
import subprocess

from . import build_legacy_weapon_selection_diagnostic_v1 as select
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_stock_switch_selectors_v1 import check_packet_changes, checked_observation
from .current_capture_2000938.destination_dockcase_v1 import pin, require
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document


def weapon_class(hold):
    return (hold['weapon_generation'] or {}).get('class_name')


def source_pairs(forward_edits, holds, checkpoints):
    by_start = {(h['pawn_wire'], h['start']):h for h in holds}
    by_end = {(h['pawn_wire'], h['end']):h for h in holds}
    for edit in forward_edits:
        pawn,first = edit['pawn_wire'],edit['label']
        earlier, current = by_end[pawn,first-1], by_start[pawn,first]
        require(current['handle']==edit['incoming'], 'Grouped selector must bind the exact incoming generation')
        if (weapon_class(earlier),weapon_class(current)) != ('CKnife','CAK47'):
            continue
        following = current['end']+1
        returning = by_start.get((pawn,following))
        if (returning is None or weapon_class(returning)!='CKnife' or returning['handle']!=earlier['handle']
                or returning['begin_kind']!='active_change' or any(first<=t<=following for t in checkpoints)):
            continue
        yield dict(pawn=pawn,ak_tick=first,knife_tick=following,knife=returning['handle'],ak=current['handle'])


def within_preview(pair,lead):
    # Five labels of hold-through validation and one extra display label observed with native prediction.
    return pair['knife_tick']-pair['ak_tick'] <= lead+6


def prepare(grouped_path, paired_path, proof_path):
    grouped_ref,grouped = document(grouped_path)
    trial_ref,trial = document(paired_path)
    proof_ref,proof = document(proof_path)
    plan_ref, plan = document(grouped['plan']['path'])
    intent_ref,intent = document(plan['source_intents']['path'])
    require(trial['schema']=='paired-stock-selector-trial.v1'
            and proof['schema']=='paired-stock-selector-phase-comparison.v1'
            and trial_ref==proof['build'] and grouped_ref==trial['grouped_build']
            and plan_ref==grouped['plan'] and intent_ref==trial['source_intents']==plan['source_intents']
            and grouped['candidate']==trial['parent']
            and grouped['source']==trial['source']==intent['source']==plan['source'],
            'Exact grouped, original and paired native trial chain required')
    checked_observation(proof['parent'],grouped['parent'])
    checked_observation(proof['candidate'],trial['candidate'])
    short = proof['windows']['short_hold']
    require(all(short['gates'][key] is True for key in ('forward','reverse','stable','complete_edges'))
            and short['candidate']['first_ak']==trial['forward']['label']
            and short['candidate']['first_knife_return']==trial['reverse']['label'],
            'Exact native continuity in both directions is required')

    source, parent = grouped['source'],grouped['candidate']
    events = event_rows(Path(source['path']))
    require(len(events)==grouped['source_events'], 'Original event count changed')
    pairs = list(source_pairs(grouped['edited_selections'],intent['hold_intervals'],intent['checkpoints']))
    source_edges = select.recorded_edges(intent,events)
    requests = {}
    for row in pairs:
        t,w = row['knife_tick'],row['pawn']
        edge = source_edges[t][w]
        require(edge['incoming']==row['knife'] and not edge['plant'], 'Exact original reverse switch required')
        requests.setdefault(t,{})[w] = edge
    original = select.command_witnesses(source,requests)
    matches, pending = select.matched_edges(intent['origin'],requests,original)
    found = {(e['label'],g['pawn_wire']) for g in matches for e in g['edges']}
    admitted = []
    for row in pairs:
        key = row['knife_tick'],row['pawn']
        if key not in found:
            continue
        command, = original[key]
        lead = select.value(command,4,0)-select.value(command,5,0)
        if within_preview(row,lead):
            admitted.append(dict(row,lead=lead))
    target = {}
    for row in admitted:
        t,w = row['knife_tick'],row['pawn']
        target.setdefault(t,{})[w] = requests[t][w]
    existing = select.command_witnesses(parent,target)
    requested = {(t,w) for t,actors in target.items() for w in actors}
    require(requested and requested==existing.keys() and all(existing[k]==original[k] for k in requested),
            'Selected original reverse commands must survive byte for byte')
    scopes,pending_target = select.matched_edges(intent['origin'],target,existing)
    require(not pending_target and {(e['label'],g['pawn_wire']) for g in scopes for e in g['edges']}==requested,
            'Every selected reverse must have one exact selector')
    [expected] = trial['edited_selections']
    require((expected['label'],expected['pawn_wire']) in requested
            and target[expected['label']][expected['pawn_wire']]['incoming']==expected['incoming'],
            'The source rule must reproduce the exact native-proven reverse')
    return dict(grouped_build=grouped_ref,paired_build=trial_ref,phase_proof=proof_ref,source_intents=intent_ref,
        source=source,parent=parent,origin=intent['origin'],pairs=admitted,scopes=scopes,
        source_pairs=len(pairs),without_exact_source_command=len(pending),
        matched_beyond_preview=len(found)-len(admitted)), events


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for option in ('grouped-build','paired-build','phase-proof','out'):
        parser.add_argument('--'+option,type=Path,required=True)
    args=parser.parse_args(argv)
    out=fresh_directory(args.out)
    plan,events=prepare(args.grouped_build,args.paired_build,args.phase_proof)
    out.mkdir()
    plan_ref=dump(out/'plan.json',plan)
    encoded,edited,skipped=select.build(read_demo(plan['parent']['path']),plan['origin'],plan['scopes'])
    require(not skipped and len(edited)==len(plan['pairs']) and all('selector' in e for e in edited),
            'Exactly the planned reverse selectors must change')
    candidate=out/'candidate.dem'
    with candidate.open('xb') as stream:
        stream.write(encoded)
    del encoded
    check_packet_changes(plan['parent']['path'],candidate,plan,edited)
    require(events==event_rows(candidate)==event_rows(Path(plan['parent']['path'])), 'Original event sequence changed')
    tools=Toolset()
    for operation in (['verify'],['roundtrip','--limit','100000000','--include-full-packets']):
        data=subprocess.check_output([str(tools.tool('demo-writer')),*operation,str(candidate)],encoding='utf8',timeout=600)
        (out/(operation[0]+'.log')).write_text(data,encoding='utf8')
    tools.check_unchanged()
    print(dump(out/'build.json',dict(schema='legacy-paired-selector-candidate.v1',producer=pin(__file__),plan=plan_ref,
        source=plan['source'],parent=plan['parent'],candidate=pin_demo(candidate),source_events=len(events),
        edited_selections=edited,frames_saved=0,native_qualified=False,conversion_qualified=False,promoted=False)))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
