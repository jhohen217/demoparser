"""Score action/switch timelines using source events, cooldowns and assets.

Animation vectors and gameplay animation state/time are comparison outputs.
The command plan is not an input to the predictor.
"""
import argparse
import collections
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .control_ready_gun_seed_v1 import ready_static_opening
from .source_action_timing_v1 import gun_action_profile,select_action_clip
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence,compiled_kind
from .source_knife_intents_v1 import knife_intent
from .source_gameplay_timestamp_v1 import state_timestamp
from .installed_weapon_action_data_v1 import WeaponActionData
from .installed_item_models_v1 import item_models
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import source_weapon_events
from .extract_legacy_action_intents_v1 import event_projection
from .build_viewmodel_draw_timing_v1 import f32
from .dockcase_output_path_v1 import fresh_directory


def context(references,bank,*,control_flag='action_switch_control_requested'):
    io.require(control_flag in('action_switch_control_requested','return_reload_control_requested'),'Known source control mode required')
    docs=[io.document(p) for p in references];original=docs[0][1]
    source=original['source'];pawn=original['pawn_identity']
    io.require(pin_demo(source['path'])==source,'Unchanged native source required')
    cap_ref,cap=io.document(original['capture']['path'])
    io.require(cap_ref==original['capture'] and cap['recorded_demo']==source and
        cap['state']=='observations_collected' and cap['owned_process_closed'] and
        cap['process_exit_code']==0 and cap['owned_record_retired'] and cap['runtime_unchanged'] and
        cap.get(control_flag) is True and
        len(cap['draw_switch_steps'])==len(cap['draw_switch_plan']['rows']), 'Complete closed action control required')
    samples={};entries={}
    for _,d in docs:
        io.require(d['source']==source and d['pawn_identity']==pawn and d['interval']==original['interval'] and
            d['source_lifetime_generation_verified'],'Matching exact-generation references required')
        for sample in d['samples']:
            io.require(sample['tick']not in samples or samples[sample['tick']]==sample,'Conflicting overlap')
            samples[sample['tick']]=sample
        for h,e in d['weapons'].items():
            if h not in entries or int(e['tick'])<int(entries[h]['tick']):entries[h]=e
    ticks=sorted(samples);io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'Full consecutive source timeline required')
    catalog=item_models(sorted({w['m_iItemDefinitionIndex']for s in samples.values()for w in s['weapon_states'].values()}))
    names={w['item_def_index']:w['name']for w in catalog['items']}
    kinds={name:compiled_kind(bank,name)for name in names.values()}
    events=source_weapon_events.read_events(Path(source['path']))
    io.require(not any(e['name']in('player_death','player_hurt')and ticks[0]<=e['tick']<=ticks[-1]for e in events),
        'No damaged/dead calibration pawn')
    actions={};primary=set()
    for event in events:
        if event['name']not in('weapon_fire','weapon_reload')or event['tick']not in samples:continue
        who=event_projection(event['keys']['userid_pawn'])
        if who['index15']!=pawn['index']:continue
        io.require(who['serial_low10']==pawn['serial']&1023,'Event generation differs')
        tick=event['tick'];s=samples[tick];w=s['weapon_states'][str(s['active_handle'])]
        kind=kinds[names[w['m_iItemDefinitionIndex']]]
        if kind=='knife':
            io.require(event['name']=='weapon_fire','Unexpected knife reload');primary.add(tick)
        else:
            io.require(kind=='gun','Unexpected action family')
            if event['name']=='weapon_fire':io.require(event['keys']['weapon']==names[w['m_iItemDefinitionIndex']],
                'Firing event and actual active weapon disagree')
            io.require(tick not in actions,'Ambiguous action order')
            actions[tick]='fire'if event['name']=='weapon_fire'else'reload'
    previous=None
    for tick in ticks:
        s=samples[tick];h=s['active_handle'];w=s['weapon_states'][str(h)]
        if previous and previous['active_handle']==h:
            before=previous['weapon_states'][str(h)];kind=kinds[names[w['m_iItemDefinitionIndex']]]
            if kind=='knife':
                action=knife_intent(before,w,primary_fire=tick in primary,
                    server_tick=s['recorded_server_tick'],interval=original['interval'])
                if action:actions[tick]=action
            elif kind=='gun'and before['m_bInReload']is False and w['m_bInReload']is True:
                io.require(actions.get(tick)in(None,'reload'),'Ambiguous fire/reload edge');actions[tick]='reload'
        elif tick in primary:raise ValueError('Knife switch and attack coincide without qualified source order')
        previous=s
    first=samples[ticks[0]];w=first['weapon_states'][str(first['active_handle'])];name=names[w['m_iItemDefinitionIndex']]
    io.require(kinds[name]=='gun'and first['pawn_state']['m_bIsScoped']is False,'Source-ready gun opening required')
    _,graph,clips=bank.weapon(name);profile=gun_action_profile(graph,clips,weapon=name,source_ammo=w['m_iClip1'])
    _,draw=select_action_clip(graph,clips,'actions/Actions/SM/Deploying')
    transition=[n['m_flDuration']for p,n in zip(graph['m_nodePaths'],graph['m_nodes'])if p=='actions/Actions/SM/Global Transitions/Idle']
    io.require(len(transition)==1,'One compiled draw return required')
    opening=ready_static_opening(w,tick=ticks[0],server_tick=first['recorded_server_tick'],interval=original['interval'],
        entry_tick=int(entries[str(first['active_handle'])]['tick']),draw_duration=draw['m_flDuration'],
        idle_duration=profile['idle']['m_flDuration'],settle_duration=max(transition[0],profile['return_duration'],profile['reload_return_duration']),
        shoot_duration=profile['shoot']['m_flDuration'],actions=[dict(tick=t)for t in actions if t<=ticks[0]])
    return dict(docs=docs,source=source,pawn=pawn,capture=cap,capture_ref=cap_ref,samples=samples,
        ticks=ticks,names=names,kinds=kinds,catalog=catalog,actions=actions,opening=opening,interval=original['interval'])


def score(ctx,bank,sequence_type=SourceWeaponTimingSequence):
    identity=tuple(ctx['pawn'][k]for k in('index','class_id','serial'))
    seq=sequence_type(bank,pawn_index=identity[0],class_id=identity[1],serial=identity[2],
        interval=ctx['interval'],action_scale=1,empty_overlay_tracks=True)
    data=WeaponActionData(bank);previous=None;codes={};stamps={};last_action={};bad=[];time_bad=[];switches=[];checks=0
    for tick in ctx['ticks']:
        sample=ctx['samples'][tick];h=sample['active_handle'];w=sample['weapon_states'][str(h)]
        io.require(w['ownership_role']=='owned'and w['m_flWeaponActionPlaybackRate']==1 and
            sample['pawn_state']['m_bIsScoped']is False,'Unmodified owned unscoped source required')
        name=ctx['names'][w['m_iItemDefinitionIndex']];kind=ctx['kinds'][name]
        before=None if seq.last is None else dict(kind=seq.kind,phase=seq.last['phase'])
        seed=ctx['opening']['kind']if previous is None else'draw'if previous!=h else None
        action=ctx['actions'].get(tick)
        row=seq.advance(tick=tick,identity=identity,weapon_handle=h,weapon=name,ammo=w['m_iClip1'],seed=seed,
            action=action,server_tick=sample['recorded_server_tick'],throw_strength=w.get('m_flThrowStrength'))
        if action:last_action[h]=action
        vector_ok=row['payload'].hex()==sample['native_hex'];state_ok=row['gameplay_state']==w['m_iWeaponGameplayAnimState']
        if not vector_ok or not state_ok:bad.append(dict(tick=tick,phase=row['phase'],vector_exact=vector_ok,state_exact=state_ok))
        if seed=='draw'or action or previous is not None and codes.get(h)!=row['gameplay_state']:
            stamps[h]=state_timestamp(kind,action,server_tick=sample['recorded_server_tick'],interval=ctx['interval'],
                fields=w,action_data=data.get(name),deploy=seed=='draw')
        codes[h]=row['gameplay_state']
        if h in stamps:
            checks+=1
            if stamps[h]!=f32(w['m_flWeaponGameplayAnimStateTimestamp']):
                time_bad.append(dict(tick=tick,kind=kind,action=action,expected=stamps[h],actual=w['m_flWeaponGameplayAnimStateTimestamp']))
        if row['outgoing_mode']:
            old=sample['weapon_states'][str(previous)];codes[previous]=row['outgoing_gameplay_state'];stamps[previous]=stamps[h]
            io.require(row['outgoing_gameplay_state']==old['m_iWeaponGameplayAnimState'],'Outgoing scalar state differs')
            checks+=1
            if stamps[previous]!=f32(old['m_flWeaponGameplayAnimStateTimestamp']):
                time_bad.append(dict(tick=tick,kind=before['kind'],outgoing=True,expected=stamps[previous],actual=old['m_flWeaponGameplayAnimStateTimestamp']))
            switches.append(dict(tick=tick,outgoing=before['kind'],incoming=kind,phase=before['phase'],
                action=last_action.get(previous),mode=row['outgoing_mode'],full_vector_exact=vector_ok))
        io.require(seq.snapshot(tick=tick,identity=identity)==row,'Checkpoint advanced action clock')
        previous=h
    return dict(ticks=len(ctx['ticks']),mismatches=bad,timestamp_mismatches=time_bad,
        full_vectors_exact=len(ctx['ticks'])-sum(not r['vector_exact']for r in bad),
        gameplay_states_exact=len(ctx['ticks'])-sum(not r['state_exact']for r in bad),
        timestamp_checks=checks,switches=switches,weapon_action_data=data.receipt(ctx['names'].values()))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True)
    for k in('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library);ctx=context(a.reference,bank)
    result=score(ctx,bank)
    io.require(not result['mismatches']and not result['timestamp_mismatches'],'Full action timeline differs: '+str((result['mismatches']+result['timestamp_mismatches'])[:8]))
    counts=collections.Counter()
    for sw in result['switches']:
        action=sw['action'];case=None
        if sw['phase']in('fire','reload'):case=sw['phase']
        elif sw['phase']=='attack'and action:case='knife_primary'if action.startswith('primary_')else'knife_secondary'
        if case:counts[case,sw['incoming']]+=1
    expected={(r['action'],r['incoming'])for r in ctx['capture']['draw_switch_plan']['expected_action_cases']}
    io.require(expected<=set(counts)and all(counts[k]>=3 for k in expected),'Three observed interruptions per requested action/family required')
    io.require(pin_demo(ctx['source']['path'])==ctx['source'],'Source changed')
    sources=('source_weapon_timing_sequence_v1.py','source_knife_intents_v1.py','knife_attack_timing_v1.py',
        'source_gameplay_timestamp_v1.py','gun_timing_clock_v1.py','source_action_timing_v1.py',
        'build_viewmodel_draw_timing_v1.py','network_anim_timing_v1.py','viewmodel_timing_sequence_v1.py',
        'knife_idle_timing_v1.py','knife_deploy_timing_v1.py','source_fire_clip_selection_v1.py',
        'source_reload_clip_selection_v1.py','grenade_timing_clock_v1.py','c4_timing_clock_v1.py',
        'control_ready_gun_seed_v1.py','installed_weapon_action_data_v1.py')
    result.update(source=ctx['source'],capture=ctx['capture_ref'],references=[r for r,_ in ctx['docs']],
        window=[ctx['ticks'][0],ctx['ticks'][-1]],opening=ctx['opening'],source_actions=ctx['actions'],
        action_pairs=[dict(action=x,incoming=y,count=n)for(x,y),n in sorted(counts.items())],
        native_recipe_used_as_input=False,native_gameplay_animation_state_or_time_used_as_input=False)
    report=dict(schema='source-action-switch-timeline-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n))for n in sources],resource_bank=bank.receipt(),
        result=result,conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:result[k]for k in('ticks','full_vectors_exact','gameplay_states_exact','timestamp_checks','action_pairs')}))


if __name__=='__main__':main()
