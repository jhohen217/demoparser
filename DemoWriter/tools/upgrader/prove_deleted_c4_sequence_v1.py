"""Score full C4 plant timelines through exact deletion and automatic gun draw."""
import argparse
import json
import math
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .source_c4_intents_v1 import c4_intent,c4_placement_edge
from .c4_timing_clock_v1 import C4TimingClock
from .installed_item_models_v1 import item_models
from .source_gameplay_timestamp_v1 import state_timestamp
from .build_viewmodel_draw_timing_v1 import f32


def merge_observations(before, after):
    """Allow added audit fields, while refusing any changed shared value."""
    if isinstance(before, dict) and isinstance(after, dict):
        result=dict(before)
        for key,value in after.items():
            result[key]=merge_observations(result[key],value) if key in result else value
        return result
    io.require(type(before) is type(after) and before==after,'Conflicting source overlap')
    return before


def prove(references,bank):
    docs=[io.document(p)for p in references];firstdoc=docs[0][1];source=firstdoc['source'];pawn=firstdoc['pawn_identity']
    io.require(pin_demo(source['path'])==source,'Unchanged source required')
    samples={}
    for ref,doc in docs:
        io.require(doc['schema']in('native-viewmodel-switch-reference.v1','native-viewmodel-deletion-switch-reference.v1')
            and doc['source']==source and doc['pawn_identity']==pawn and doc['interval']==firstdoc['interval'],
            'Matching exact-generation source references required')
        for sample in doc['samples']:
            tick=sample['tick']
            samples[tick]=merge_observations(samples[tick],sample) if tick in samples else sample
    ticks=sorted(samples);io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'Dense plant/deletion timeline required')
    catalog=item_models(sorted({w['m_iItemDefinitionIndex']for s in samples.values()for w in s['weapon_states'].values()}))
    names={r['item_def_index']:r['name']for r in catalog['items']}
    seq=SourceWeaponTimingSequence(bank,pawn_index=pawn['index'],class_id=pawn['class_id'],serial=pawn['serial'],
        interval=firstdoc['interval'],action_scale=1,empty_overlay_tracks=True)
    identity=tuple(pawn[k]for k in('index','class_id','serial'));previous=None;first=None;actions=[];deleted=[];bad=[]
    timestamp=None;prior_state=None;predecessor_time_misses=[];incoming_time_checks=0;placements=[]
    for tick in ticks:
        s=samples[tick];h=s['active_handle'];fields=s['weapon_states'][str(h)];item=fields['m_iItemDefinitionIndex']
        action=None;placement=False;changed=previous is None or previous['active_handle']!=h
        if item==49 and not changed:
            action=c4_intent(previous['weapon_states'][str(h)],fields)
            placement=c4_placement_edge(previous['weapon_states'][str(h)],fields)
        if first is None:
            if action!='c4_plant':previous=s;continue
            profile=C4TimingClock(bank,first_tick=tick,interval=firstdoc['interval'],action_scale=1).profile
            settle=math.ceil((profile['draw']['m_flDuration']+profile['transition_seconds'])/firstdoc['interval'])
            io.require(fields['ownership_role']=='owned'and s['recorded_server_tick']-fields['m_nDeployTick']>settle,
                'Source-settled idle plant required; no native animation state/time seed')
            first=tick;seed='c4_plant'
        else:seed='draw'if changed else None
        removal=s.get('deleted_outgoing')
        if removal:
            io.require(previous['active_handle']==removal['handle']==s['outgoing_handle'] and
                str(removal['handle'])not in s['weapon_states']and not removal['current_snapshot_present']and
                removal['last_live_tick']==tick-1 and removal['event']['tick']==tick and
                removal['event']['class_name']=='CC4','Exact deleted C4 sidecar required')
        row=seq.advance(tick=tick,identity=identity,weapon_handle=h,weapon=names[item],ammo=fields.get('m_iClip1'),
            seed=seed,action=action,server_tick=s['recorded_server_tick'],
            outgoing_disposition='deleted_predecessor'if removal else'owned')
        if timestamp is None or changed or action or placement or row['gameplay_state']!=prior_state:
            timestamp=state_timestamp(seq.kind,'c4_place'if placement else action,server_tick=s['recorded_server_tick'],
                interval=firstdoc['interval'],fields=fields,deploy=changed)
        native_time=f32(fields['m_flWeaponGameplayAnimStateTimestamp'])
        if deleted or removal:
            io.require(timestamp==native_time,'Incoming gameplay timestamp differs at '+str(tick))
            incoming_time_checks+=1
        elif timestamp!=native_time:
            predecessor_time_misses.append(dict(tick=tick,predicted=timestamp,native=native_time))
        if row['payload'].hex()!=s['native_hex']or row['gameplay_state']!=fields['m_iWeaponGameplayAnimState']:
            bad.append(dict(tick=tick,predicted=row['payload'].hex(),native=s['native_hex']))
        if removal:
            io.require(row['outgoing_gameplay_state']is None,'Deleted entity cannot receive scalar output')
            deleted.append(dict(tick=tick,removed=removal['handle'],incoming=h,mode=row['outgoing_mode']))
        elif row['outgoing_mode']:
            io.require(row['outgoing_gameplay_state']==s['weapon_states'][str(previous['active_handle'])]['m_iWeaponGameplayAnimState'],
                'Living outgoing scalar state differs')
        io.require(seq.snapshot(tick=tick,identity=identity)==row,'Checkpoint advanced the clock')
        if action:actions.append(dict(tick=tick,action=action))
        if placement:placements.append(tick)
        previous=s;prior_state=row['gameplay_state']
    io.require(not bad,'Plant/deletion vectors differ: '+str(bad[:8]))
    io.require(not predecessor_time_misses,'Predecessor C4 gameplay timestamps differ: '+str(predecessor_time_misses[:8]))
    io.require(len(placements)==1,'One source-observed completed-plant placement edge required')
    io.require(len(deleted)==1 and len(actions)>=4,'A complete plant/deletion and prior source actions required')
    return dict(source=source,references=[r for r,d in docs],window=[first,ticks[-1]],ticks=ticks[-1]-first+1,
        full_vectors_exact=ticks[-1]-first+1,gameplay_states_exact=ticks[-1]-first+1,
        full_gameplay_timestamps_exact=ticks[-1]-first+1,placement_ticks=placements,
        incoming_gameplay_timestamps_exact=incoming_time_checks,
        predecessor_timestamp_mismatches=predecessor_time_misses,
        predecessor_timestamp_qualified=not predecessor_time_misses,
        actions=actions,deleted_switches=deleted,item_catalog=catalog,
        native_vectors_used_as_inputs=False,native_gameplay_animation_state_or_time_used_as_inputs=False,
        deleted_entity_current_fields_synthesized=False,frames_saved=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True)
    for k in('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library);result=prove(a.reference,bank)
    report=dict(schema='source-deleted-c4-plant-clock-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n))for n in('source_weapon_timing_sequence_v1.py','c4_timing_clock_v1.py',
            'source_c4_intents_v1.py','viewmodel_timing_sequence_v1.py','gun_timing_clock_v1.py',
            'weapon_deletion_generation_v1.py','source_gameplay_timestamp_v1.py')],
        resource_bank=bank.receipt(),result=result,conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:result[k]for k in('ticks','full_vectors_exact','gameplay_states_exact','deleted_switches')}))


if __name__=='__main__':main()
