"""Score a complete controlled grenade timeline from source operands only."""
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
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence,compiled_kind
from .source_grenade_intents_v1 import grenade_intent
from .source_gameplay_timestamp_v1 import state_timestamp
from .build_viewmodel_draw_timing_v1 import f32


def prove(references,bank,*,gameplay_timestamps=False):
    docs=[io.document(path) for path in references];original=docs[0][1]
    source=original['source'];pawn=original['pawn_identity'];samples={}
    io.require(pin_demo(source['path'])==source,'Unchanged grenade source required')
    for ref,d in docs:
        io.require(d['schema']=='native-viewmodel-switch-reference.v1' and d['source']==source
            and d['pawn_identity']==pawn and d['interval']==original['interval'],'Matching grenade source/pawn required')
        for sample in d['samples']:
            io.require(sample['tick'] not in samples or samples[sample['tick']]==sample,'Overlapping source states disagree')
            samples[sample['tick']]=sample
    ticks=sorted(samples);io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'One full consecutive control timeline required')
    items={s['m_iItemDefinitionIndex'] for sample in samples.values() for s in sample['weapon_states'].values()}
    catalog=item_models(sorted(items));names={i['item_def_index']:i['name'] for i in catalog['items']}
    events=list(source_weapon_events.read_events(Path(source['path'])))
    io.require(not any(e['name']=='player_death' or e['name']=='player_hurt'
        and (e['keys']['dmg_health'] or e['keys']['dmg_armor']) for e in events),'Damaged/dead calibration pawn')
    sequence=SourceWeaponTimingSequence(bank,pawn_index=pawn['index'],class_id=pawn['class_id'],serial=pawn['serial'],
        interval=original['interval'],action_scale=1,empty_overlay_tracks=True)
    identity=(pawn['index'],pawn['class_id'],pawn['serial']);previous=None;actions=[];switches=[];bad=[];checkpoints=0
    counts={};previous_handle=None;timestamps={};codes={};time_bad=[];time_checks=0;opening_time_skips=0
    for tick in ticks:
        sample=samples[tick];handle=sample['active_handle'];state=sample['weapon_states'][str(handle)]
        weapon=names[state['m_iItemDefinitionIndex']];kind=compiled_kind(bank,weapon);changed=previous_handle!=handle
        action=None
        if previous and previous_handle==handle and kind=='grenade':
            before=previous['weapon_states'][str(handle)]
            action=grenade_intent(before,state)
        if action:actions.append(dict(tick=tick,handle=handle,action=action,strength=state['m_flThrowStrength']))
        seed=None
        if changed:
            seed='draw'
            if previous is None:
                io.require(kind=='gun' and state['m_fLastShotTime']==0 and state['m_bInReload'] is False
                    and state['m_iClip1']>0 and all(state['m_nNext'+side+'AttackTick']+
                        state['m_flNext'+side+'AttackTickRatio']<=sample['recorded_server_tick'] for side in ('Primary','Secondary')),
                    'Source-ready static gun opening required for this control')
                seed='static_idle'
        result=sequence.advance(tick=tick,identity=identity,weapon_handle=handle,weapon=weapon,
            ammo=state.get('m_iClip1'),seed=seed,action=action,throw_strength=state.get('m_flThrowStrength'),
            server_tick=sample['recorded_server_tick'])
        equal=result['payload'].hex()==sample['native_hex'];state_equal=result['gameplay_state']==state['m_iWeaponGameplayAnimState']
        if not equal or not state_equal:bad.append(dict(tick=tick,phase=result['phase'],vector_equal=equal,state_equal=state_equal,
            predicted_hex=result['payload'].hex(),native_hex=sample['native_hex']))
        if gameplay_timestamps:
            if seed=='draw'or action or previous is not None and codes.get(handle)!=result['gameplay_state']:
                timestamps[handle]=state_timestamp(kind,action,server_tick=sample['recorded_server_tick'],
                    previous_server_tick=previous['recorded_server_tick']if previous else None,
                    interval=original['interval'],fields=state,deploy=seed=='draw')
            codes[handle]=result['gameplay_state']
            if handle in timestamps:
                time_checks+=1
                if timestamps[handle]!=f32(state['m_flWeaponGameplayAnimStateTimestamp']):
                    time_bad.append(dict(tick=tick,expected=timestamps[handle],native=state['m_flWeaponGameplayAnimStateTimestamp']))
            else:opening_time_skips+=1
        if result['outgoing_mode']:
            old=sample['weapon_states'][str(previous_handle)]
            io.require(result['outgoing_gameplay_state']==old['m_iWeaponGameplayAnimState'],'Outgoing weapon state differs')
            if gameplay_timestamps:
                time_checks+=1
                if timestamps[handle]!=f32(old['m_flWeaponGameplayAnimStateTimestamp']):
                    time_bad.append(dict(tick=tick,outgoing=True,expected=timestamps[handle],native=old['m_flWeaponGameplayAnimStateTimestamp']))
            switches.append(dict(tick=tick,mode=result['outgoing_mode'],vector_equal=equal))
        if tick%64==0:
            io.require(sequence.snapshot(tick=tick,identity=identity)==result,'Checkpoint advanced grenade clock');checkpoints+=1
        counts[kind]=counts.get(kind,0)+1;previous=sample;previous_handle=handle
    io.require(sum(a['action']=='grenade_charge' for a in actions)>=3
        and sum(a['action']=='grenade_throw' for a in actions)>=3
        and {a['strength'] for a in actions if a['action']=='grenade_throw'}=={0,.5,1},'All three source throw modes required')
    io.require(not bad,'Source-built grenade timeline differs: '+str(bad[:8]))
    if gameplay_timestamps:io.require(time_checks and not time_bad,'Source grenade gameplay timestamps differ: '+str(time_bad[:8]))
    result=dict(source=source,references=[r for r,d in docs],window=[ticks[0],ticks[-1]],ticks=len(ticks),
        full_vectors_exact=len(ticks),gameplay_states_exact=len(ticks),family_ticks=counts,
        source_actions=actions,switches=switches,read_only_checkpoint_checks=checkpoints,item_catalog=catalog,
        native_recipe_bytes_used_as_inputs=False,native_gameplay_state_used_as_input=False,frames_saved=0)
    if gameplay_timestamps:result.update(gameplay_timestamp_checks=time_checks,gameplay_timestamp_mismatches=time_bad,
        opening_timestamp_skipped_ticks=opening_time_skips)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True)
    p.add_argument('--gameplay-timestamps',action='store_true',help='Also qualify source-derived current and living outgoing scalar timestamps')
    for key in ('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+key,type=Path,required=True)
    args=p.parse_args(argv);fresh_directory(args.out)
    bank=ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    result=prove(args.reference,bank,gameplay_timestamps=args.gameplay_timestamps)
    source_names=('grenade_timing_clock_v1.py','source_grenade_intents_v1.py','source_weapon_timing_sequence_v1.py','viewmodel_timing_sequence_v1.py',
        'source_action_timing_v1.py','network_anim_timing_v1.py','build_viewmodel_draw_timing_v1.py',
        'gun_timing_clock_v1.py','knife_attack_timing_v1.py','knife_idle_timing_v1.py','weapon_idle_driver_2000943_v1.py',
        'source_fire_clip_selection_v1.py','source_reload_clip_selection_v1.py','installed_item_models_v1.py','c4_timing_clock_v1.py','knife_deploy_timing_v1.py','source_gameplay_timestamp_v1.py')
    report=dict(schema='source-grenade-timeline-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in source_names],resource_bank=bank.receipt(),result=result,
        conversion_qualified=False,promoted=False)
    args.out.mkdir();(args.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('ticks','full_vectors_exact','gameplay_states_exact','family_ticks','source_actions','switches')}))


if __name__=='__main__':main()
