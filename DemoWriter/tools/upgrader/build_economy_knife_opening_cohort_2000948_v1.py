"""Test a source-derived economy-knife opening clock on the original match."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import apply_timeline
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import Lifetimes
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import source_weapon_events
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .source_gameplay_timestamp_v1 import state_timestamp
from .source_knife_opening_v1 import legacy_spawn_seed, opening_profile, source_spawns
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .timing_signal_deltas_v1 import SignalDeltas, expand_signals


def read(ref):
    actual, value = document(ref['path'])
    io.require(actual == ref, 'Opening source changed: ' + ref['path'])
    return value


def construct(source, signals, ticks, hold, seed, bank, weapon, pawn_class, sample_labels):
    actor = source['actor']
    pawn, wire = actor['pawn'], actor['pawn_wire']
    identity = pawn, pawn_class, wire >> 14
    handle, end = hold['handle'], hold['end']
    sequence = SourceWeaponTimingSequence(bank,pawn_index=pawn,class_id=pawn_class,serial=wire >> 14,
        interval=signals['interval'], action_scale=1, empty_overlay_tracks=True)
    delta, recipes, expected = SignalDeltas(), [], []
    clock = seed['timestamp']
    state = None
    for t in range(seed['draw_tick'],ticks[0]):
        value = sequence.advance(tick=t,identity=identity,weapon_handle=handle,weapon=weapon,ammo=None,
            seed='draw' if t == seed['draw_tick'] else None,server_tick=signals['origin']+t)
        state = value['gameplay_state']
    changes = [row for row in source['changes'] if row['tick'] <= ticks[-1]]
    for row in expand_signals(changes,ticks):
        t, subject, fields = row['tick'], row['pawn'], row['weapon']
        delta.observe(t,row['handle'],subject,fields)
        if t > end:
            continue
        io.require(row['handle'] == handle and subject['m_iHealth'] > 0 and subject['m_lifeState'] == 0 and
            fields['m_iItemDefinitionIndex'] == hold['item'] and wire in (fields['m_hOwnerEntity'],fields['m_hParent']) and
            not subject['m_bIsLookingAtWeapon'] and not subject['m_bIsHoldingLookAtWeapon'],
            'Exact inactive-overlay original knife hold required at '+str(t))
        row_value = sequence.advance(tick=t,identity=identity,weapon_handle=handle,weapon=weapon,ammo=None,
            seed='draw' if t == seed['draw_tick'] else None,server_tick=signals['origin']+t)
        value = row_value['gameplay_state']
        if state is not None and value != state:
            clock = state_timestamp('knife',None,server_tick=signals['origin']+t,interval=signals['interval'],fields=fields)
        state = value
        recipes.append(dict(tick=t,handle=handle,state=state,timestamp=clock,hex=row_value['payload'].hex(),
                            outgoing_handle=None,outgoing_state=None))
        if t in sample_labels:
            expected.append(dict(tick=t,pawn=pawn,wire=wire,handle=handle,item=hold['item'],
                subclass=fields['m_nSubclassID'],phase=row_value['phase'],state=state,timestamp=clock,
                snapshot={k:subject[k] for k in ('m_iHealth','m_lifeState','m_hActiveWeapon')}))
    return delta.records, recipes, expected


def main():
    p = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for key in ('trace','gap-census','pickup-proof','base-build','probe-plan','out'):
        p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args()
    fresh_directory(a.out)
    support=fresh_directory(a.out.with_name(a.out.name+'-inputs'))
    trace_ref,trace=document(a.trace)
    census_ref,census=document(a.gap_census)
    control_ref,control=document(a.pickup_proof)
    base_ref,base_build=document(a.base_build)
    plan_ref,plan=document(a.probe_plan)
    signals=read(trace['signals'])
    intents=read(signals['intents'])
    source,base=trace['source'],base_build['base']
    io.require(source == base_build['source'] == signals['source'] == plan['source'] and
               pin_demo(source['path']) == source and pin_demo(base['path']) == base,
               'Exact original and converted base required')
    holds=census['opening_knife_spans']
    items={h['item'] for h in holds}
    trials=control['results']
    cap=read(control['capture'])
    io.require(items=={500,508,514,516,518} and len(trials)==12 and
               Counter(p['window']['trial']['item'] for p in trials) == {item:2 for item in items|{42}} and
               all(r['unarmed_before_equip'] and r['best_offsets']==[1] and
                   r['deploy_stamp_matches_server_tick'] and r['equip_packet_retains_previous_vector'] and
                   r['native_item']==42 for r in trials) and not control['economy_spawn_qualified'] and
               cap['state']=='observations_collected' and cap['owned_process_closed'] and cap['frames_saved']==0 and
               pin_demo(control['source']['path'])==control['source'], 'Exact stock-carrier pickup evidence required')
    env=control['resource_bank']['environment']
    bank=ResourceBank(Path(control['resource_bank']['manifest']['path']).parents[1],exporter=env['exporter']['path'],
                      vrf_library=Path(env['libraries'][0]['path']).parent)
    profile_ref,profile=opening_profile(bank)
    io.require(profile['first_evaluated_tick_after_spawn']==1 and bank.environment==env,
               'Installed stock spawn delay must agree with the tested pickup delay')
    seeds=source_spawns(source_weapon_events.read_events(Path(source['path'])),signals,intents,items)
    tools=Toolset()
    classes, labels=class_and_packet_index(base['path'])
    pawn_class,timing=timing_field(base['path'])
    lifetimes=Lifetimes(json.loads(subprocess.check_output(
        [str(tools.tool('inspect-entity-events')),base['path']],timeout=120)))
    ticks=[t for t in signals['observed_ticks'] if t <= max(h['end'] for h in holds)+1]
    io.require(ticks==list(range(2,ticks[-1]+1)) and set(ticks)<=set(labels) and signals['checkpoints'][0]==0 and
               not set(ticks).intersection(signals['checkpoints']), 'Dense original opening after the tick-zero checkpoint required')
    by_pawn={r['actor']['pawn']:r for r in signals['actors']}
    support.mkdir()
    result_actors=[]
    predictions=[]
    opening=[]
    plans=[]
    for i,hold in enumerate(sorted(holds,key=lambda h:h['item'])):
        entry=by_pawn[hold['pawn']]
        data=read(entry['signals'])
        actor=data['actor']
        wire=actor['pawn_wire']
        start,end=hold['start'],hold['end']
        first=next(expand_signals(data['changes'],ticks))
        seed=legacy_spawn_seed(seeds[wire],first,pawn=wire,origin=signals['origin'],interval=signals['interval'],draw_delay=1)
        io.require(seed and seed['handle']==hold['handle'] and seed['item']==hold['item'] and start==ticks[0] and
                   not any(e['pawn_wire']==wire and start<=e['tick']<=end for e in intents['actions']),
                   'Exact source spawn and action-free opening required')
        samples=(19+4*i,78+3*i)
        delta,recipes,expected=construct(data,signals,ticks,hold,seed,bank,hold['weapon'],pawn_class,samples)
        io.require(len(recipes)==hold['ticks'] and [r['tick'] for r in expected]==list(samples),
                   'Complete opening reconstruction and native sample labels required')
        sig_ref=dump(support/(str(hold['pawn'])+'-signals.json'),dict(actor=actor,changes=delta))
        actor_ref=dump(support/(str(hold['pawn'])+'-actor.json'),dict(actor=actor,source_signals=sig_ref,recipes=recipes,
            spans=[dict(start=start,end=end,status='built_pending_native',reason=None),
                   dict(start=end+1,end=ticks[-1],status='gap',reason='opening_probe_reset')]))
        result_actors.append(dict(actor=actor,trace=actor_ref))
        opening.append(dict(hold=hold,seed=seed,original_signals=entry['signals'],rows=len(recipes)))
        predictions.extend(expected)
        plans.extend(dict(pawn=r['pawn'],pawn_wire_handle=wire,player=actor['player'],tick=r['tick'],start=start,end=end,
            handle=r['handle'],weapon_class='CKnife',subclass=r['subclass'],source_snapshot=r['snapshot'],
            candidate_snapshot=r['snapshot']) for r in expected)
    count=sum(x['rows'] for x in opening)
    patch=dict(source=source,actors=result_actors,counts=dict(built_pending_native=count,gap=len(ticks)*len(holds)-count),
        gap_reasons=dict(opening_probe_reset=len(ticks)*len(holds)-count))
    patch_ref=dump(support/'trace.json',dict(patch,producer=io.pin(__file__),continuous_trace=trace_ref,gap_census=census_ref,
        pickup_controls=control_ref,stock_spawn_profile=profile_ref,base_build=base_ref,native_plan_parent=plan_ref,
        opening=opening,expected_native=sorted(predictions,key=lambda row:row['tick']),
        hypothesis='Use the stock spawn offset with the measured economy model draw clock',
        production_qualified=False))
    handles={str(h['handle']) for h in holds}
    generations={key:signals['weapon_generations'][key] for key in handles}
    pins={k:base_build[k] for k in ('writer','resident_auditor','schema_reader')}
    io.require(all(io.pin(r['path'])==r for r in pins.values()), 'Exact base writer and auditors required')
    apply_timeline(a.out,trace_pin=patch_ref,trace=patch,signals=dict(observed_ticks=ticks,checkpoints=[0],
        weapon_generations=generations),base=base,**pins,external_receipt=base_build['external_base_receipt'],
        tools=tools,classes=classes,pawn_class=pawn_class,timing_path=timing,lifetimes=lifetimes)
    build_ref,build=document(a.out/'pilot.json')
    io.require(build['observed_built_actor_ticks']==count and build['original_events_unchanged'] and
               build['original_event_count']==base_build['original_event_count'], 'Every opening row and original event required')
    checked=subprocess.run([str(tools.tool('demo-writer')),'roundtrip','--limit','100000000','--include-full-packets',
        build['output']['path']],capture_output=True,check=True,timeout=180)
    (a.out/'roundtrip.log').write_bytes(checked.stdout+checked.stderr)
    all_points=sorted(plan['points']+plans,key=lambda row:row['tick'])
    groups={(r['weapon_class'],r['subclass']) for r in all_points}
    for side, demo in (('base',base),('output',build['output'])):
        native=dict(plan,candidate=demo,points=all_points,source_class_subclass_groups=len(groups),
                    covered_groups=len(groups),economy_opening_trace=patch_ref,economy_opening_build=build_ref)
        native.pop('ssg08_timing_probe',None)
        print(dump(support/(side+'-native-plan.json'),native),flush=True)
    print('Native labels',*(r['tick'] for r in sorted(predictions,key=lambda row:row['tick'])),flush=True)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
