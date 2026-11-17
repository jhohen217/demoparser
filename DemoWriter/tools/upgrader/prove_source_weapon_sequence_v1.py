"""Score complete source-built timelines, including outgoing weapon contexts."""
import argparse
import json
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
from .control_ready_gun_seed_v1 import ready_static_opening
from .source_gameplay_timestamp_v1 import state_timestamp
from .build_viewmodel_draw_timing_v1 import f32
from .installed_weapon_action_data_v1 import WeaponActionData
from .scope_input_timing_v1 import compatible_scope_clock,scope_change,calibrated_scope_profile


def prove(references,bank):
    action_data=WeaponActionData(bank)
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
            if handle not in entries or int(entry['tick'])<int(entries[handle]['tick']):entries[handle]=entry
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
    opening=None;rejections=[]
    for i,sample in enumerate(samples):
        if i>0 and sample['active_handle']!=samples[i-1]['active_handle']:
            opening=dict(kind='draw',source_tick=sample['tick'],source='Observed active-handle edge',
                source_gameplay_animation_state_used=False,source_gameplay_animation_timestamp_used=False)
            break
        state=sample['weapon_states'][str(sample['active_handle'])]
        name=names[state['m_iItemDefinitionIndex']]
        try:
            flags=sample.get('pawn_state',{})
            io.require(type(flags.get('m_bIsScoped'))is bool and
                not any(flags.get(k)is True for k in ('m_bIsLookingAtWeapon','m_bIsHoldingLookAtWeapon')),
                'Explicit source scope flag and no observed inspect input required for opening')
            _,graph,clips=bank.weapon(name)
            profile=gun_action_profile(graph,clips,weapon=name,source_ammo=state['m_iClip1'],allow_looping_idle=True)
            _,draw=select_action_clip(graph,clips,'actions/Actions/SM/Deploying')
            transitions=[n['m_flDuration']for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])
                if p=='actions/Actions/SM/Global Transitions/Idle']
            io.require(len(transitions)==1,'One compiled draw return required')
            opening=ready_static_opening(state,tick=sample['tick'],server_tick=sample['recorded_server_tick'],
                interval=original['interval'],entry_tick=int(entries[str(sample['active_handle'])]['tick']),
                draw_duration=draw['m_flDuration'],idle_duration=profile['idle']['m_flDuration'],
                settle_duration=max(transitions[0],profile['return_duration'],profile['reload_return_duration']),
                shoot_duration=profile['shoot']['m_flDuration'],actions=source_actions)
        except (ValueError,KeyError)as error:
            rejections.append(dict(tick=sample['tick'],reason=str(error)));continue
        break
    io.require(opening is not None,'No source-only settled opening in the control window')
    original_window=list(ticks);samples=samples[i:];ticks=ticks[i:]
    warmup=ticks[0]if opening['kind']=='draw'else None
    sequence=SourceWeaponTimingSequence(bank,**dict(pawn_index=pawn['index'],class_id=pawn['class_id'],serial=pawn['serial']),
        interval=original['interval'],action_scale=1,empty_overlay_tracks=True)
    identity=(pawn['index'],pawn['class_id'],pawn['serial'])
    full=states=0;mismatches=[];switches=[];prior_handle=None;opening_seed=None
    codes={};stamps={};timestamp_checks=0;scoped_ticks=0;scoped_shots=[];prior_scoped=False
    previous_sample=None;scope_inputs=[];scope_profile_ref=None;scope_phases={}
    for sample in samples:
        tick=sample['tick'];handle=sample['active_handle'];state=sample['weapon_states'][str(handle)]
        io.require(state['m_flWeaponActionPlaybackRate']==1 and not state.get('m_bIsInStealthReload',False),
                   'Unqualified source action scale or stealth reload')
        changed=prior_handle!=handle;seed=None;seed_start=None
        if changed:
            seed='draw'
            if prior_handle is None:seed=opening['kind'];opening_seed=opening
        old=sample['weapon_states'].get(str(prior_handle),{})
        row=sequence.advance(tick=tick,identity=identity,weapon_handle=handle,
            weapon=names[state['m_iItemDefinitionIndex']],ammo=state.get('m_iClip1'),
            action=actions.get(tick),seed=seed,seed_start_tick=seed_start,server_tick=sample['recorded_server_tick'],
            outgoing_disposition=old.get('ownership_role','owned'))
        scope_input=False;data=action_data.get(names[state['m_iItemDefinitionIndex']])
        if previous_sample and prior_handle==handle and data.get('m_nZoomLevels',0)>0:
            _,graph,scope_clips=bank.weapon(names[state['m_iItemDefinitionIndex']])
            if compatible_scope_clock(graph,names[state['m_iItemDefinitionIndex']],data,scope_clips):
                scope_input=scope_change(previous_sample['weapon_states'][str(handle)],state,
                    previous_sample['pawn_state'],sample['pawn_state'],action=actions.get(tick))
                if scope_input:
                    io.require(row['phase']in('idle','draw_return'),'Scope input interrupts an unqualified source phase')
                    scope_profile_ref,scope_profile=calibrated_scope_profile()
                    io.require(source['sha256']!=scope_profile['calibration_source']['sha256'],
                        'Scope qualification must use a recording independent of calibration')
                    data=dict(data,scope_cooldown_seconds=scope_profile['scope_cooldown_seconds'])
                    scope_inputs.append(tick)
                    scope_phases[str(tick)]=row['phase']
        full_ok=row['payload'].hex()==sample['native_hex']
        state_ok=row['gameplay_state']==state['m_iWeaponGameplayAnimState']
        changed_state=codes.get(handle)!=row['gameplay_state']
        if changed and seed=='draw'or prior_handle is not None and (changed_state or changed or actions.get(tick)or scope_input):
            stamps[handle]=state_timestamp('gun','scope'if scope_input else actions.get(tick),server_tick=sample['recorded_server_tick'],
                interval=original['interval'],fields=state,action_data=data,
                deploy=changed and seed=='draw')
        codes[handle]=row['gameplay_state']
        if handle in stamps:
            io.require(stamps[handle]==f32(state['m_flWeaponGameplayAnimStateTimestamp']),
                'Source-built gun state timestamp differs: '+str(dict(source=Path(source['path']).parent.name,tick=tick,
                    weapon=names[state['m_iItemDefinitionIndex']],state=row['gameplay_state'],action=actions.get(tick),
                    expected=stamps[handle],actual=state['m_flWeaponGameplayAnimStateTimestamp'])));timestamp_checks+=1
        scoped=sample.get('pawn_state',{}).get('m_bIsScoped')is True
        scoped_ticks+=scoped
        if actions.get(tick)=='fire'and(scoped or prior_scoped):scoped_shots.append(tick)
        if tick!=warmup:full+=full_ok;states+=state_ok
        if changed and prior_handle is not None:
            io.require(row['outgoing_gameplay_state']==old['m_iWeaponGameplayAnimState'],'Departing source action state differs')
            codes[prior_handle]=row['outgoing_gameplay_state']
            stamps[prior_handle]=stamps[handle]
            io.require(stamps[prior_handle]==f32(old['m_flWeaponGameplayAnimStateTimestamp']),
                'Source-built outgoing gun state timestamp differs at '+str(tick));timestamp_checks+=1
            switches.append(dict(tick=tick,outgoing=prior_handle,incoming=handle,mode=row['outgoing_mode'],
                                 full_vector_exact=full_ok))
        if tick!=warmup and(not full_ok or not state_ok):
            mismatches.append(dict(tick=tick,full_vector_exact=full_ok,gameplay_state_exact=state_ok,
                                  actual_hex=row['payload'].hex(),native_hex=sample['native_hex']))
        io.require(sequence.snapshot(tick=tick,identity=identity)==row,'Checkpoint snapshot advanced the clock')
        prior_handle=handle
        prior_scoped=scoped
        previous_sample=sample
    io.require(pin_demo(source['path'])==source,'Source changed during scoring')
    scored_first=ticks[0]+int(warmup is not None);scored_count=ticks[-1]-scored_first+1
    return dict(source=source,references=[r for r,_ in documents],item_catalog=catalog,
        window=[scored_first,ticks[-1]],source_window=[original_window[0],original_window[-1]],
        excluded_prefix_ticks=len(original_window)-scored_count,opening_rejections=rejections,
        warmup_tick=warmup,ticks=scored_count,opening_seed=opening_seed,
        source_state_timestamp_checks=timestamp_checks,scoped_ticks=scoped_ticks,scoped_shot_ticks=scoped_shots,
        scope_input_ticks=scope_inputs,scope_input_phases=scope_phases,scope_profile=scope_profile_ref,
        weapon_action_data=action_data.receipt(names.values()),
        full_vectors_exact=full,gameplay_states_exact=states,
        switches=switches,mismatches=mismatches,
        source_item_aliases=[dict(class_name=entries[h]['weapon_class'],item_id=s['m_iItemDefinitionIndex'],
            actual_weapon=names[s['m_iItemDefinitionIndex']]) for h in entries
            for s in [next(sample['weapon_states'][h] for sample in samples_by_tick.values() if h in sample['weapon_states'])]],
        native_recipe_bytes_used_as_inputs=False,native_gameplay_state_used_as_input=False,frames_saved=0)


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
    io.require(all(r['ticks']==r['full_vectors_exact']==r['gameplay_states_exact']for r in results),
        'Source-built gun timing/state differences: '+str([r['mismatches'][:5]for r in results]))
    sources=('source_weapon_timing_sequence_v1.py','gun_timing_clock_v1.py','source_action_timing_v1.py',
        'viewmodel_timing_sequence_v1.py','build_viewmodel_draw_timing_v1.py','network_anim_timing_v1.py',
        'source_fire_clip_selection_v1.py','source_reload_clip_selection_v1.py','installed_item_models_v1.py',
        'knife_attack_timing_v1.py','knife_idle_timing_v1.py','weapon_idle_driver_2000943_v1.py','grenade_timing_clock_v1.py','c4_timing_clock_v1.py','knife_deploy_timing_v1.py','control_ready_gun_seed_v1.py','source_gameplay_timestamp_v1.py','installed_weapon_action_data_v1.py','scope_input_timing_v1.py')
    result=dict(schema='source-weapon-timeline-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in sources],resource_bank=bank.receipt(),
        weapon_idle_driver=driver_profile(),results=results,
        conversion_qualified=False,promoted=False)
    args.out.mkdir();(args.out/'proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps([{k:r[k] for k in ('window','ticks','full_vectors_exact','gameplay_states_exact','switches')} for r in results]))


if __name__=='__main__':main()
