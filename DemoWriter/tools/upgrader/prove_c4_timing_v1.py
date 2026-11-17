"""Compare source-observed C4 redraws and complete surrounding knife clocks."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence


def prove(reference,bank,*,first,last):
    ref,d=io.document(reference);source=d['source'];identity=d['pawn_identity']
    io.require(pin_demo(source['path'])==source,'Unchanged native C4 source required')
    io.require(d['schema']=='native-viewmodel-switch-reference.v1','Exact native source generations required')
    samples={s['tick']:s for s in d['samples']}
    io.require(type(first) is int and type(last) is int and first<=last
        and set(range(first,last+1))<=samples.keys(),'One dense C4 interval required')
    initial=samples[first]
    io.require(initial['outgoing_handle'] is not None and
        initial['weapon_states'][str(initial['outgoing_handle'])]['m_iItemDefinitionIndex']==49,
        'Start at a source-observed C4-to-knife draw; opening C4 phase is not seeded')
    seq=SourceWeaponTimingSequence(bank,pawn_index=identity['index'],class_id=identity['class_id'],
        serial=identity['serial'],interval=d['interval'],action_scale=1,empty_overlay_tracks=True)
    life=tuple(identity[k] for k in ('index','class_id','serial'));previous=None;switches=[];draws=[];checks=0;counts={}
    for tick in range(first,last+1):
        s=samples[tick];handle=s['active_handle'];state=s['weapon_states'][str(handle)];item=state['m_iItemDefinitionIndex']
        io.require(item in (42,49,59) and state['m_flWeaponActionPlaybackRate']==1,'Explicit C4/default knife control required')
        if item==49:io.require(state.get('m_bStartedArming') is False,'Draw control cannot stand in for plant/abort timing')
        weapon={42:'weapon_knife',49:'weapon_c4',59:'weapon_knife_t'}[item]
        changed=previous is None or previous!=handle
        row=seq.advance(tick=tick,identity=life,weapon_handle=handle,weapon=weapon,
            ammo=None,seed='draw' if changed else None,server_tick=s['recorded_server_tick'])
        io.require(row['payload'].hex()==s['native_hex'],'C4 full vector mismatch at '+str(tick))
        io.require(row['gameplay_state']==state['m_iWeaponGameplayAnimState'],'C4 gameplay state mismatch at '+str(tick))
        if changed and item==49:draws.append(tick)
        if previous is not None and changed:
            old=s['weapon_states'][str(previous)]
            io.require(row['outgoing_gameplay_state']==old['m_iWeaponGameplayAnimState'],'C4 outgoing gameplay state mismatch')
            switches.append(dict(tick=tick,mode=row['outgoing_mode']))
        if tick%64==0:
            io.require(seq.snapshot(tick=tick,identity=life)==row,'Checkpoint advanced C4 clock');checks+=1
        counts[weapon]=counts.get(weapon,0)+1;previous=handle
    io.require(len(draws)>=3,'Three independently observed C4 redraws required')
    return dict(reference=ref,source=source,window=[first,last],ticks=last-first+1,
        full_vectors_exact=last-first+1,gameplay_states_exact=last-first+1,family_ticks=counts,
        c4_draws=draws,switches=switches,read_only_checkpoint_checks=checks,
        opening='Source-observed knife draw; no incoming/outgoing native clock or gameplay-state seed.',
        native_recipe_bytes_used_as_inputs=False,native_gameplay_state_used_as_input=False,frames_saved=0)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for key in ('reference','resource-bank','exporter','vrf-library','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--from-tick',type=int,required=True);p.add_argument('--to-tick',type=int,required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    bank=ResourceBank(a.resource_bank,exporter=a.exporter,vrf_library=a.vrf_library)
    result=prove(a.reference,bank,first=a.from_tick,last=a.to_tick)
    sources=('c4_timing_clock_v1.py','source_weapon_timing_sequence_v1.py','viewmodel_timing_sequence_v1.py',
        'network_anim_timing_v1.py','build_viewmodel_draw_timing_v1.py','source_action_timing_v1.py',
        'knife_idle_timing_v1.py','knife_attack_timing_v1.py','weapon_idle_driver_2000943_v1.py',
        'gun_timing_clock_v1.py','grenade_timing_clock_v1.py','knife_deploy_timing_v1.py')
    report=dict(schema='source-c4-draw-timing-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(n)) for n in sources],resource_bank=bank.receipt(),result=result,
        plant_qualified=False,conversion_qualified=False,promoted=False)
    a.out.mkdir();(a.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':main()
