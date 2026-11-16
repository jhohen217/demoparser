"""Score the continuous source-intent clock against recorded native vectors.

Native payloads are read only for scoring. Clock seeds, events, rate and weapon
selection come from the independently audited source fields and held timeline;
clips/transitions come directly from the installed compiled resources.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .gun_timing_clock_v1 import GunTimingClock
from .network_anim_timing_v1 import decode
from .source_reload_intents_v1 import reload_edges,merge_reload_intents
from .viewmodel_sync_catalog_v1 import weapon_branches


def prove(reference,bank):
    ref,document=io.document(reference)
    io.require(document['schema']=='native-viewmodel-action-reference.v1'
               and pin_demo(document['source']['path'])==document['source'],
               'Unchanged independently audited native source required')
    samples=document['samples'];first=samples[0]['tick'];last=samples[-1]['tick']
    io.require([s['tick'] for s in samples]==list(range(first,last+1)),
               'Dense chronological native reference required')
    source_weapon=document['source_weapon'];cls=source_weapon['weapon_class']
    compact=cls.removeprefix('CWeapon').removeprefix('C').lower()
    root=bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph')
    names=[name for name in weapon_branches(root)['weapons'] if name[7:].replace('_','')==compact]
    io.require(len(names)==1,'Unambiguous source weapon branch required')
    weapon=names[0];root,graph,clips=bank.weapon(weapon)
    state=samples[0]['source']['m_iWeaponGameplayAnimState']
    if state==11:
        io.require(first==int(source_weapon['tick']),'Draw seed must start at the independently observed switch')
        seed='draw'
    else:
        io.require(state==50,'Reference must begin at a source-proven draw or static idle');seed='static_idle'
    rate=samples[0]['source']['m_flWeaponActionPlaybackRate']
    io.require(all(s['source']['m_flWeaponActionPlaybackRate']==rate
                   and not s['source']['m_bIsInStealthReload'] for s in samples),
               'Unqualified playback-rate change or stealth reload in reference')
    actions={}
    for event in document['source_events']:
        if not first<=event['tick']<=last:continue
        io.require(event['name'] in ('weapon_fire','weapon_reload'),'Unqualified source action')
        io.require(event['tick'] not in actions,'Two source actions need explicit within-tick order')
        if event['name']=='weapon_fire':
            io.require(event['keys']['weapon']==weapon,'Source event weapon differs from held graph')
        actions[event['tick']]='fire' if event['name']=='weapon_fire' else 'reload'
    actions,inferred=merge_reload_intents(actions,reload_edges(samples))
    clock=GunTimingClock(root,graph,clips,weapon,first_tick=first,interval=document['interval'],
                         action_scale=rate,seed=seed,empty_overlay_tracks=True,
                         initial_ammo=samples[0]['source']['m_iClip1'])
    key=weapon_branches(root)['weapons'][weapon]['node_key']
    mismatches=[];full=active=states=0
    for sample in samples:
        row=clock.advance(sample['tick'],action=actions.get(sample['tick']),
                          ammo_after_shot=sample['source']['m_iClip1'] if actions.get(sample['tick'])=='fire' else None,
                          ammo_before_reload=sample['source']['m_iClip1'] if actions.get(sample['tick'])=='reload' else None)
        expected=bytes.fromhex(sample['native_hex']);actual=row['payload']
        native_children=decode(expected)['root']['children']
        selected=[c for c in native_children if c['key']==key]
        io.require(len(selected)==1,'Native recording lacks the selected exact weapon graph')
        full_ok=expected==actual
        active_ok=selected[0]==decode(actual)['root']['children'][0]
        state_ok=row['gameplay_state']==sample['source']['m_iWeaponGameplayAnimState']
        full+=full_ok;active+=active_ok;states+=state_ok
        if not full_ok or not state_ok:
            mismatches.append(dict(tick=sample['tick'],full_vector_exact=full_ok,
                active_graph_exact=active_ok,gameplay_state_exact=state_ok,
                native_child_keys=[c['key'] for c in native_children],
                actual_hex=actual.hex(),native_hex=expected.hex()))
    return dict(reference=ref,source=document['source'],weapon=weapon,window=[first,last],
        seed=seed,ticks=len(samples),source_actions=len(actions),inferred_reload_intents=inferred,full_vectors_exact=full,
        active_graphs_exact=active,gameplay_states_exact=states,mismatches=mismatches,
        native_vectors_used_as_templates=False,frames_saved=0,
        limitation='Independent outgoing-weapon evaluation is not inferred by a single-weapon clock.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,required=True,action='append')
    for name in ('resource-bank','exporter','vrf-library','out'):
        p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args(argv);fresh_directory(args.out)
    bank=ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    results=[prove(reference,bank) for reference in args.reference]
    modules=('gun_timing_clock_v1.py','source_action_timing_v1.py','viewmodel_timing_sequence_v1.py',
        'build_viewmodel_draw_timing_v1.py','network_anim_timing_v1.py','viewmodel_sync_catalog_v1.py',
        'source_fire_clip_selection_v1.py','source_reload_clip_selection_v1.py','source_reload_intents_v1.py')
    report=dict(schema='continuous-source-gun-clock-proof.v1',producer=io.pin(__file__),
        sources=[io.pin(Path(__file__).with_name(name)) for name in modules],
        resource_bank=bank.receipt(),results=results,conversion_qualified=False,promoted=False)
    args.out.mkdir();(args.out/'proof.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps([{k:r[k] for k in ('weapon','window','ticks','full_vectors_exact',
        'active_graphs_exact','gameplay_states_exact')} for r in results]))


if __name__=='__main__':main()
