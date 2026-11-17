"""Qualify an acquired knife's source-bound deploy/idle/switch timing.

Economy subclass controls retain the default item carrier. Bind the requested
installed model to the exact live native handle and its recorded generation;
never relabel every default knife as the requested variant.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .installed_item_models_v1 import item_models
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .knife_deploy_timing_v1 import deploy_profile
from .external_cs2_upgrader_v1 import source_weapon_events
from .build_viewmodel_draw_timing_v1 import f32


def prove(references,bank,*,require_idle_cycles=False):
    docs=[io.document(p)for p in references];d=docs[0][1];source=d['source'];pawn=d['pawn_identity'];samples={}
    capture_ref,capture=io.document(d['capture']['path'])
    io.require(capture_ref==d['capture'] and pin_demo(source['path'])==source
        and capture['recorded_demo']==source and capture['state']=='observations_collected','Unchanged complete native knife control required')
    controls=capture['control_weapon_catalog']['weapons'];io.require(len(controls)==1,'One knife control required')
    control=controls[0];variant=control.get('requested_variant')
    requested=variant['item_def_index'] if variant else control['item_def_index']
    catalog=item_models([requested]);expected=catalog['items'][0];model=expected['model'];weapon=expected['name']
    io.require(control['model']==model,'Requested knife model differs from installed item')
    native=[s for s in capture['samples'] if s['weapon']['model_name']==model and s['weapon']['bone_count']>0]
    io.require(len(native)>=3,'Three exact live model/handle observations required')
    handles={s['active_weapon_wire_handle'] for s in native}
    for ref,doc in docs:
        io.require(doc['schema']=='native-viewmodel-switch-reference.v1' and doc['source']==source
            and doc['capture']==capture_ref and doc['pawn_identity']==pawn and doc['interval']==d['interval']
            and doc.get('source_lifetime_generation_verified') is True,'Exact source/capture/generation references required')
        for s in doc['samples']:
            io.require(s['tick']not in samples or samples[s['tick']]==s,'Overlapping source knife snapshots disagree')
            samples[s['tick']]=s
    ticks=sorted(samples);io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'One dense source knife timeline required')
    available={h for s in samples.values()for h in s['weapon_states']}
    io.require({str(h)for h in handles}<=available,'Live knife handles absent from reference')
    identities={}
    for s in samples.values():
        for h,w in s['weapon_states'].items():
            if int(h)not in handles:continue
            identity=(w['m_nSubclassID'],w['m_hModel'],w['m_iItemDefinitionIndex'])
            io.require(w['m_hModel']>0 and (h not in identities or identities.get(h)==identity),'Knife model/subclass/carrier changed within generation')
            identities[h]=identity
    io.require(all(row[2]in (42,59)for row in identities.values()),'Native knife control carrier must remain explicit')
    switches=[s for s in samples.values()if s['outgoing_handle'] in handles and s['active_handle']not in handles]
    io.require(switches,'Observed knife-to-pistol draw required to start known history')
    warmup=min(s['tick']for s in switches)
    io.require(not any(e['name']=='weapon_fire' and e['tick']>=warmup
        for e in source_weapon_events.read_events(Path(source['path']))),'Knife deploy control includes an attack')
    items={w['m_iItemDefinitionIndex']for s in samples.values()for w in s['weapon_states'].values()}
    carriers=item_models(sorted(items));names={i['item_def_index']:i['name']for i in carriers['items']}
    seq=SourceWeaponTimingSequence(bank,pawn_index=pawn['index'],class_id=pawn['class_id'],serial=pawn['serial'],
        interval=d['interval'],action_scale=1,empty_overlay_tracks=True)
    life=tuple(pawn[k]for k in ('index','class_id','serial'));previous=None;count=0;scored_switches=[];idle={};checks=0;bad=[];family={}
    states={};stamps={};timestamp_checks=0
    for tick in range(warmup,ticks[-1]+1):
        s=samples[tick];handle=s['active_handle'];w=s['weapon_states'][str(handle)];is_knife=handle in handles
        name=weapon if is_knife else names[w['m_iItemDefinitionIndex']]
        io.require(w['m_flWeaponActionPlaybackRate']==1 and w['ownership_role']=='owned','Unmodified owned action-rate control required')
        if not is_knife:io.require(w['m_iClip1']>0 and not w['m_bInReload'] and w['m_fLastShotTime']==0,'Unfired loaded fallback required')
        row=seq.advance(tick=tick,identity=life,weapon_handle=handle,weapon=name,ammo=w.get('m_iClip1'),
            seed='draw'if previous!=handle else None,server_tick=s['recorded_server_tick'])
        if states.get(handle)!=row['gameplay_state']:
            stamps[handle]=f32(s['recorded_server_tick']*d['interval'])
            states[handle]=row['gameplay_state']
        io.require(stamps[handle]==w['m_flWeaponGameplayAnimStateTimestamp'],'Knife incoming state timestamp differs at '+str(tick))
        timestamp_checks+=1
        if row['outgoing_mode']:
            states[previous]=row['outgoing_gameplay_state'];stamps[previous]=f32(s['recorded_server_tick']*d['interval'])
            io.require(stamps[previous]==s['weapon_states'][str(previous)]['m_flWeaponGameplayAnimStateTimestamp'],
                'Knife outgoing state timestamp differs at '+str(tick));timestamp_checks+=1
        if tick!=warmup:
            count+=1;family[name]=family.get(name,0)+1
            if row['payload'].hex()!=s['native_hex'] or row['gameplay_state']!=w['m_iWeaponGameplayAnimState']:
                bad.append(dict(tick=tick,phase=row['phase'],predicted=row['payload'].hex(),native=s['native_hex']))
            if row['outgoing_mode']:
                io.require(row['outgoing_gameplay_state']==s['weapon_states'][str(previous)]['m_iWeaponGameplayAnimState'],
                    'Knife outgoing gameplay state differs')
                scored_switches.append(dict(tick=tick,mode=row['outgoing_mode']))
            if tick%64==0:
                io.require(seq.snapshot(tick=tick,identity=life)==row,'Checkpoint advanced knife clock');checks+=1
            for event in getattr(seq.clock,'events',[]):idle[event['tick']]=event
        previous=handle
    io.require(not bad,'Knife deploy timeline differs: '+str(bad[:10]))
    io.require(sum(s['active_handle']in handles and s['outgoing_handle']is not None
        for s in samples.values()if s['tick']>warmup)>=3,'Three observed knife redraws required')
    if require_idle_cycles:io.require(len(idle)>=3,'Three source-built knife idle cycles required')
    _,graph,clips=bank.weapon(weapon);profile=deploy_profile(graph,clips)
    return dict(source=source,capture=capture_ref,references=[r for r,d in docs],requested_item=catalog,
        native_model=model,source_generations={h:dict(subclass=v[0],model_id=v[1],carrier_item=v[2])for h,v in identities.items()},
        weapon=weapon,window=[warmup+1,ticks[-1]],ticks=count,full_vectors_exact=count,gameplay_states_exact=count,
        family_ticks=family,switches=scored_switches,idle_events=list(idle.values()),read_only_checkpoint_checks=checks,
        source_state_timestamp_checks=timestamp_checks,
        warmup=dict(tick=warmup,source='Observed fallback draw',not_scored_reason='Outgoing opening knife phase is not inferred; fallback draw is advanced once before scoring.'),
        timing_equivalent_resources=profile['timing_equivalent_resources'],clip_choice_resolved=profile['clip_choice_resolved'],
        native_recipe_bytes_used_as_inputs=False,native_gameplay_state_used_as_input=False,frames_saved=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True)
    for k in ('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--require-idle-cycles',action='store_true');a=p.parse_args(argv);fresh_directory(a.out)
    bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library)
    result=prove(a.reference,bank,require_idle_cycles=a.require_idle_cycles)
    sources=('knife_deploy_timing_v1.py','source_weapon_timing_sequence_v1.py','knife_idle_timing_v1.py',
        'weapon_idle_driver_2000943_v1.py','viewmodel_timing_sequence_v1.py','build_viewmodel_draw_timing_v1.py',
        'source_action_timing_v1.py','network_anim_timing_v1.py','installed_item_models_v1.py',
        'gun_timing_clock_v1.py','knife_attack_timing_v1.py','grenade_timing_clock_v1.py','c4_timing_clock_v1.py')
    report=dict(schema='source-knife-deploy-sequence-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n))for n in sources],resource_bank=bank.receipt(),result=result,
        conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:result[k]for k in ('ticks','full_vectors_exact','gameplay_states_exact','weapon','switches','idle_events')}))


if __name__=='__main__':main()
