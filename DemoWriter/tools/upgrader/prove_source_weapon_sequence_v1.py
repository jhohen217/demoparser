"""Score complete source-built timelines, including outgoing weapon contexts."""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .installed_item_models_v1 import item_models
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .source_action_timing_v1 import select_action_clip,gun_action_profile
from .weapon_idle_driver_2000943_v1 import driver_profile


def finished_draw_seed(bank,weapon,state,sample,interval,events,entry):
    """Anchor a recent completed draw to original state/deploy clocks."""
    root,graph,clips=bank.weapon(weapon)
    _,clip=select_action_clip(graph,clips,'actions/Actions/SM/Deploying')
    nodes=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes']) if p=='actions/Actions/SM/Deploying']
    io.require(len(nodes)==1 and not nodes[0]['m_bUseActualElapsedTimeInStateForTimedEvents'],
               'Source draw completion rule is not qualified')
    event=[e for e in nodes[0]['m_timedRemainingEvents'] if e['m_ID']=='WPN_ACTION_COMPLETE']
    io.require(len(event)==1 and event[0]['m_comparisionOperator']=='LessThanEqual',
               'One resource-derived draw completion event required')
    steps=math.ceil((clip['m_flDuration']-event[0]['m_flTimeValueSeconds'])/interval)
    completed=state['m_flWeaponGameplayAnimStateTimestamp']/interval
    io.require(abs(completed-round(completed))<1e-4
        and round(completed)-state.get('m_nDeployTick',-1)==steps and state.get('m_bInReload') is False,
        'Opening source idle cannot be anchored to an uninterrupted draw')
    first=sample['tick']-(sample['recorded_server_tick']-round(completed))-(steps-1)
    io.require(int(entry['tick'])<=first<=sample['tick']
        and not any(first<=e['tick']<=sample['tick'] for e in events),
        'A preceding source action interrupts the inferred draw history')
    return first


def prove(references,bank):
    documents=[io.document(path) for path in references]
    original=documents[0][1];source=original['source'];pawn=original['pawn_identity']
    io.require(pin_demo(source['path'])==source,'Native control changed')
    samples={};entries={}
    for _,document in documents:
        io.require(document['schema']=='native-viewmodel-switch-reference.v1'
            and document['source']==source and document['pawn_identity']==pawn
            and document['interval']==original['interval'],'Matching source/pawn/clock required')
        for sample in document['samples']:
            tick=sample['tick'];io.require(tick not in samples or samples[tick]==sample,'Overlapping source snapshots disagree')
            samples[tick]=sample
        for handle,entry in document['weapons'].items():
            if handle in entries:
                io.require(all(entries[handle][k]==entry[k] for k in ('weapon_class','subclass_id','handle','weapon_entity')),
                           'Source item generation differs between windows')
            entries[handle]=entry
    ticks=sorted(samples);io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'One uninterrupted source timeline required')
    samples=[samples[t] for t in ticks]
    samples_by_tick={s['tick']:s for s in samples}
    item_ids={state['m_iItemDefinitionIndex'] for sample in samples for state in sample['weapon_states'].values()}
    catalog=item_models(sorted(item_ids));names={r['item_def_index']:r['name'] for r in catalog['items']}
    actions={};source_actions=[]
    for event in source_weapon_events.read_events(Path(source['path'])):
        if event['name'] not in ('weapon_fire','weapon_reload'):continue
        projection=event_projection(event['keys']['userid_pawn'])
        if projection['index15']!=pawn['index']:continue
        io.require(projection['serial_low10']==pawn['serial']&1023,'Native event generation differs')
        source_actions.append(event)
        if event['tick'] not in samples_by_tick:continue
        tick=event['tick'];sample=samples[tick-ticks[0]];state=sample['weapon_states'][str(sample['active_handle'])]
        if event['name']=='weapon_fire':io.require(event['keys']['weapon']==names[state['m_iItemDefinitionIndex']],
                                                   'Event weapon differs from actual source item')
        io.require(tick not in actions,'Same-tick action order is ambiguous')
        actions[tick]='fire' if event['name']=='weapon_fire' else 'reload'
    for before,after in zip(samples,samples[1:]):
        if before['active_handle']!=after['active_handle']:continue
        handle=str(after['active_handle'])
        if before['weapon_states'][handle].get('m_bInReload') is False and after['weapon_states'][handle].get('m_bInReload') is True:
            io.require(actions.get(after['tick']) in (None,'reload'),'Source fire/reload order is ambiguous')
            actions[after['tick']]='reload'
    sequence=SourceWeaponTimingSequence(bank,**dict(pawn_index=pawn['index'],class_id=pawn['class_id'],serial=pawn['serial']),
        interval=original['interval'],action_scale=1,empty_overlay_tracks=True)
    identity=(pawn['index'],pawn['class_id'],pawn['serial'])
    full=states=0;mismatches=[];switches=[];prior_handle=None;opening_seed=None
    for sample in samples:
        tick=sample['tick'];handle=sample['active_handle'];state=sample['weapon_states'][str(handle)]
        io.require(state['m_flWeaponActionPlaybackRate']==1 and not state.get('m_bIsInStealthReload',False),
                   'Unqualified source action scale or stealth reload')
        changed=prior_handle!=handle;seed=None;seed_start=None
        if changed:
            seed='draw'
            if prior_handle is None and state['m_iWeaponGameplayAnimState']==50:
                age=sample['recorded_server_tick']*original['interval']-state['m_flWeaponGameplayAnimStateTimestamp']
                name=names[state['m_iItemDefinitionIndex']];_,graph,clips=bank.weapon(name)
                profile=gun_action_profile(graph,clips,weapon=name,source_ammo=state['m_iClip1'],allow_looping_idle=True)
                transitions=[n['m_flDuration'] for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])
                             if p=='actions/Actions/SM/Global Transitions/Idle']
                io.require(len(transitions)==1,'One compiled idle-entry transition required')
                settled=max(transitions[0],profile['return_duration'],profile['reload_return_duration'])
                if age>=settled and state.get('m_bInReload') is False:seed='static_idle'
                else:
                    seed_start=finished_draw_seed(bank,names[state['m_iItemDefinitionIndex']],state,
                        sample,original['interval'],source_actions,entries[str(handle)])
                    seed='draw_history'
            else:io.require(state['m_iWeaponGameplayAnimState']==11,'Observed source draw required')
            if prior_handle is None:opening_seed=dict(kind=seed,source_draw_start_tick=seed_start)
        old=sample['weapon_states'].get(str(prior_handle),{})
        row=sequence.advance(tick=tick,identity=identity,weapon_handle=handle,
            weapon=names[state['m_iItemDefinitionIndex']],ammo=state.get('m_iClip1'),
            action=actions.get(tick),seed=seed,seed_start_tick=seed_start,server_tick=sample['recorded_server_tick'],
            outgoing_disposition=old.get('ownership_role','owned'))
        full_ok=row['payload'].hex()==sample['native_hex']
        state_ok=row['gameplay_state']==state['m_iWeaponGameplayAnimState']
        full+=full_ok;states+=state_ok
        if changed and prior_handle is not None:
            io.require(row['outgoing_gameplay_state']==old['m_iWeaponGameplayAnimState'],'Departing source action state differs')
            switches.append(dict(tick=tick,outgoing=prior_handle,incoming=handle,mode=row['outgoing_mode'],
                                 full_vector_exact=full_ok))
        if not full_ok or not state_ok:
            mismatches.append(dict(tick=tick,full_vector_exact=full_ok,gameplay_state_exact=state_ok,
                                  actual_hex=row['payload'].hex(),native_hex=sample['native_hex']))
        io.require(sequence.snapshot(tick=tick,identity=identity)==row,'Checkpoint snapshot advanced the clock')
        prior_handle=handle
    io.require(pin_demo(source['path'])==source,'Source changed during scoring')
    return dict(source=source,references=[r for r,_ in documents],item_catalog=catalog,
        window=[ticks[0],ticks[-1]],ticks=len(ticks),opening_seed=opening_seed,
        full_vectors_exact=full,gameplay_states_exact=states,
        switches=switches,mismatches=mismatches,
        source_item_aliases=[dict(class_name=entries[h]['weapon_class'],item_id=s['m_iItemDefinitionIndex'],
            actual_weapon=names[s['m_iItemDefinitionIndex']]) for h in entries
            for s in [next(sample['weapon_states'][h] for sample in samples if h in sample['weapon_states'])]],
        native_recipe_bytes_used_as_inputs=False,frames_saved=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,required=True,action='append')
    for key in ('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+key,type=Path,required=True)
    args=p.parse_args(argv);fresh_directory(args.out)
    bank=ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    groups={}
    for path in args.reference:
        _,d=io.document(path);groups.setdefault(d['source']['sha256'],[]).append(path)
    results=[prove(paths,bank) for paths in groups.values()]
    sources=('source_weapon_timing_sequence_v1.py','gun_timing_clock_v1.py','source_action_timing_v1.py',
        'viewmodel_timing_sequence_v1.py','build_viewmodel_draw_timing_v1.py','network_anim_timing_v1.py',
        'source_fire_clip_selection_v1.py','source_reload_clip_selection_v1.py','installed_item_models_v1.py',
        'knife_attack_timing_v1.py','knife_idle_timing_v1.py','weapon_idle_driver_2000943_v1.py','grenade_timing_clock_v1.py','c4_timing_clock_v1.py','knife_deploy_timing_v1.py')
    result=dict(schema='source-weapon-timeline-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in sources],resource_bank=bank.receipt(),
        weapon_idle_driver=driver_profile(),results=results,
        conversion_qualified=False,promoted=False)
    args.out.mkdir();(args.out/'proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps([{k:r[k] for k in ('window','ticks','full_vectors_exact','gameplay_states_exact','switches')} for r in results]))


if __name__=='__main__':main()
