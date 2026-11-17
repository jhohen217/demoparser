"""Score source-driven C4 plants, cancellations and early-redraw interruptions."""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .source_c4_intents_v1 import c4_intent
from .c4_timing_clock_v1 import C4TimingClock


def prove(references,bank):
    docs=[io.document(p) for p in references];d=docs[0][1];source=d['source'];pawn=d['pawn_identity'];samples={}
    io.require(pin_demo(source['path'])==source,'Unchanged native C4 source required')
    for ref,doc in docs:
        io.require(doc['schema']=='native-viewmodel-switch-reference.v1' and doc['source']==source
            and doc['pawn_identity']==pawn and doc['interval']==d['interval'],'Matching source C4 references required')
        for s in doc['samples']:
            io.require(s['tick'] not in samples or samples[s['tick']]==s,'Overlapping source C4 snapshots disagree')
            samples[s['tick']]=s
    ticks=sorted(samples);io.require(ticks==list(range(ticks[0],ticks[-1]+1)),'One dense C4 source timeline required')
    seq=SourceWeaponTimingSequence(bank,pawn_index=pawn['index'],class_id=pawn['class_id'],serial=pawn['serial'],
        interval=d['interval'],action_scale=1,empty_overlay_tracks=True)
    life=tuple(pawn[k] for k in ('index','class_id','serial'));previous=None;actions=[];counts={};bad=[];switches=[];checks=0;first=None
    for tick in ticks:
        s=samples[tick];handle=s['active_handle'];state=s['weapon_states'][str(handle)];item=state['m_iItemDefinitionIndex']
        io.require(item in (42,49,59) and state['m_flWeaponActionPlaybackRate']==1,'Explicit C4/default knife control required')
        changed=previous is None or previous['active_handle']!=handle;action=None
        if item==49 and not changed:action=c4_intent(previous['weapon_states'][str(handle)],state)
        if first is None:
            if action!='c4_plant':previous=s;continue
            before=previous['weapon_states'][str(handle)]
            p=C4TimingClock(bank,first_tick=tick,interval=d['interval'],action_scale=1).profile
            settled=math.ceil((p['draw']['m_flDuration']+p['transition_seconds'])/d['interval'])
            io.require(before['ownership_role']=='owned' and state['ownership_role']=='owned'
                and s['recorded_server_tick']-state['m_nDeployTick']>settled,'Source-settled idle C4 opening required')
            first=tick;seed='c4_plant'
        else:seed='draw' if changed else None
        weapon={42:'weapon_knife',49:'weapon_c4',59:'weapon_knife_t'}[item]
        prior_phase=seq.last['phase'] if seq.last else 'source_settled_idle'
        row=seq.advance(tick=tick,identity=life,weapon_handle=handle,weapon=weapon,ammo=None,
            seed=seed,action=action,server_tick=s['recorded_server_tick'])
        if row['payload'].hex()!=s['native_hex'] or row['gameplay_state']!=state['m_iWeaponGameplayAnimState']:
            bad.append(dict(tick=tick,phase=row['phase'],predicted=row['payload'].hex(),native=s['native_hex']))
        if action:actions.append(dict(tick=tick,action=action,previous_phase=prior_phase))
        if row['outgoing_mode']:
            io.require(row['outgoing_gameplay_state']==s['weapon_states'][str(previous['active_handle'])]['m_iWeaponGameplayAnimState'],
                'C4 outgoing gameplay state differs')
            switches.append(dict(tick=tick,mode=row['outgoing_mode']))
        if tick%64==0:
            io.require(seq.snapshot(tick=tick,identity=life)==row,'Checkpoint advanced C4 plant clock');checks+=1
        counts[weapon]=counts.get(weapon,0)+1;previous=s
    io.require(not bad,'C4 plant full-vector differences: '+str(bad[:12]))
    io.require(first is not None and sum(a['action']=='c4_abort'for a in actions)>=3,'Repeated source plant cancellations required')
    return dict(source=source,references=[r for r,d in docs],window=[first,ticks[-1]],ticks=ticks[-1]-first+1,
        full_vectors_exact=ticks[-1]-first+1,gameplay_states_exact=ticks[-1]-first+1,family_ticks=counts,
        actions=actions,switches=switches,read_only_checkpoint_checks=checks,
        native_recipe_bytes_used_as_inputs=False,native_gameplay_state_used_as_input=False,
        seed='Source-settled idle plant, from deploy age and arming edge; no native clock/state input.',
        plant_deletion_switch_qualified=False,frames_saved=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,action='append',required=True)
    for key in ('resource-bank','exporter','vrf-library','out'):p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library)
    result=prove(a.reference,bank)
    sources=('c4_timing_clock_v1.py','source_c4_intents_v1.py','source_weapon_timing_sequence_v1.py',
        'viewmodel_timing_sequence_v1.py','source_action_timing_v1.py','build_viewmodel_draw_timing_v1.py',
        'network_anim_timing_v1.py','knife_idle_timing_v1.py','knife_attack_timing_v1.py','weapon_idle_driver_2000943_v1.py',
        'gun_timing_clock_v1.py','grenade_timing_clock_v1.py','knife_deploy_timing_v1.py')
    report=dict(schema='source-c4-plant-timing-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in sources],resource_bank=bank.receipt(),result=result,
        conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:result[k]for k in ('ticks','full_vectors_exact','gameplay_states_exact','actions','switches')}))


if __name__=='__main__':main()
