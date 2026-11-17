"""Score source-seeded throws through exact weapon deletion and auto-switch."""
import argparse
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .installed_item_models_v1 import item_models
from .source_grenade_intents_v1 import grenade_intent
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .source_gameplay_timestamp_v1 import state_timestamp
from .build_viewmodel_draw_timing_v1 import f32
from .external_cs2_upgrader_v1 import source_weapon_events


def prove(reference,bank):
    ref,doc=document(reference)
    io.require(doc['schema']=='native-viewmodel-deletion-switch-reference.v1'
        and not doc['deleted_current_snapshots_synthesized'] and doc['source_lifetime_generation_verified'],
        'Exact deletion-aware reference required')
    io.require(pin_demo(doc['source']['path'])==doc['source'],'Unchanged closed source required')
    events=source_weapon_events.read_events(Path(doc['source']['path']))
    io.require(not any(e['name']=='player_death'or e['name']=='player_hurt'
        and(e['keys']['dmg_health']or e['keys']['dmg_armor'])for e in events),'Undamaged grenade calibration pawn required')
    samples={s['tick']:s for s in doc['samples']};ticks=sorted(samples)
    io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'Dense source observations required')
    catalog=item_models(sorted({f['m_iItemDefinitionIndex']for s in samples.values()for f in s['weapon_states'].values()}))
    names={r['item_def_index']:r['name']for r in catalog['items']}
    identity=tuple(doc['pawn_identity'][k]for k in('index','class_id','serial'));cases=[]
    for switch in [s for s in samples.values()if s.get('deleted_outgoing')]:
        deletion=switch['deleted_outgoing'];old=deletion['handle'];edge=switch['tick']
        io.require(old==switch['outgoing_handle']and str(old)not in switch['weapon_states']
            and deletion['last_live_tick']==edge-1 and deletion['event']['tick']==edge
            and not deletion['current_snapshot_present'],'Exact deleted predecessor required')
        charge=[]
        for tick in range(ticks[0]+1,edge):
            before,current=samples[tick-1],samples[tick]
            if before['active_handle']==current['active_handle']==old:
                if grenade_intent(before['weapon_states'][str(old)],current['weapon_states'][str(old)])=='grenade_charge':charge.append(tick)
        io.require(charge,'A source-observed charge edge must precede deletion')
        first=charge[-1];last=edge+20
        io.require(last in samples,'Twenty incoming draw ticks required')
        seq=SourceWeaponTimingSequence(bank,pawn_index=identity[0],class_id=identity[1],serial=identity[2],
            interval=doc['interval'],action_scale=1,empty_overlay_tracks=True)
        bad=[];actions=[];previous=samples[first-1];timestamp=None;prior_state=None;predecessor_time_misses=[]
        for tick in range(first,last+1):
            s=samples[tick];h=s['active_handle'];fields=s['weapon_states'][str(h)]
            changed=h!=previous['active_handle'];action=None
            if not changed and str(h)in previous['weapon_states']and 'm_bPinPulled'in fields:
                action=grenade_intent(previous['weapon_states'][str(h)],fields)
            removed=s.get('deleted_outgoing')
            io.require(not changed or tick==edge,'Only the exact automatic switch is in this case')
            row=seq.advance(tick=tick,identity=identity,weapon_handle=h,weapon=names[fields['m_iItemDefinitionIndex']],
                ammo=fields.get('m_iClip1'),action=action,seed='grenade_charge'if tick==first else'draw'if changed else None,
                outgoing_disposition='deleted_predecessor'if removed else'owned',
                server_tick=s['recorded_server_tick'],throw_strength=fields.get('m_flThrowStrength'))
            if tick==first or changed or action or row['gameplay_state']!=prior_state:
                timestamp=state_timestamp(seq.kind,action,server_tick=s['recorded_server_tick'],
                    interval=doc['interval'],fields=fields,deploy=changed,previous_server_tick=previous['recorded_server_tick'])
            native_time=f32(fields['m_flWeaponGameplayAnimStateTimestamp'])
            if tick>=edge:
                io.require(timestamp==native_time,'Incoming gameplay timestamp differs at '+str(tick))
            elif timestamp!=native_time:
                predecessor_time_misses.append(dict(tick=tick,predicted=timestamp,native=native_time))
            if row['payload'].hex()!=s['native_hex']or row['gameplay_state']!=fields['m_iWeaponGameplayAnimState']:
                bad.append(dict(tick=tick,predicted=row['payload'].hex(),native=s['native_hex'],
                    predicted_state=row['gameplay_state'],native_state=fields['m_iWeaponGameplayAnimState']))
            io.require(seq.snapshot(tick=tick,identity=identity)==row,'Checkpoint advanced source clock')
            if removed:io.require(row['outgoing_gameplay_state']is None,'Deleted entity must receive no scalar output')
            if action:actions.append(dict(tick=tick,action=action))
            previous=s;prior_state=row['gameplay_state']
        io.require(not bad,'Deleted grenade sequence differs: '+str(bad[:8]))
        io.require(not predecessor_time_misses,'Predecessor grenade gameplay timestamps differ: '+str(predecessor_time_misses[:8]))
        io.require([a['action']for a in actions]==['grenade_charge','grenade_throw'],'One complete charge and throw required')
        cases.append(dict(window=[first,last],ticks=last-first+1,deletion_tick=edge,deleted_handle=old,
            incoming_weapon=names[switch['weapon_states'][str(switch['active_handle'])]['m_iItemDefinitionIndex']],
            grenade=names[samples[first]['weapon_states'][str(old)]['m_iItemDefinitionIndex']],
            strength=deletion['last_live_fields']['m_flThrowStrength'],actions=actions,
            predecessor_timestamp_mismatches=predecessor_time_misses,
            outgoing_mode='continue_deleted_grenade_throw'))
    io.require(len(cases)>=3 and {r['strength']for r in cases}>={0,.5,1},'All three source throw strengths required')
    return dict(reference=ref,source=doc['source'],cases=cases,total_exact_ticks=sum(r['ticks']for r in cases),
        full_gameplay_timestamps_exact=sum(r['ticks']for r in cases),
        incoming_gameplay_timestamps_exact=21*len(cases),
        predecessor_timestamp_qualified=not any(r['predecessor_timestamp_mismatches']for r in cases),
        deleted_entity_current_fields_synthesized=False,native_recipe_used_as_input=False,
        native_gameplay_animation_state_or_time_used_as_input=False,frames_saved=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for k in('reference','resource-bank','exporter','vrf-library','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library);result=prove(a.reference,bank)
    names=('source_weapon_timing_sequence_v1.py','grenade_timing_clock_v1.py','source_grenade_intents_v1.py',
        'viewmodel_timing_sequence_v1.py','weapon_deletion_generation_v1.py','source_gameplay_timestamp_v1.py')
    report=dict(schema='source-deleted-grenade-clock-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n))for n in names],resource_bank=bank.receipt(),
        result=result,conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(ticks=result['total_exact_ticks'],cases=result['cases'])))


if __name__=='__main__':main()
