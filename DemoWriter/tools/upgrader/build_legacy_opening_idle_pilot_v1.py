"""Emit a bounded diagnostic for source-proven settled opening guns.

This is a prefix pilot, never a complete converted match. The source predicate
is rechecked at every requested original snapshot, and the exact-generation
writer accounts for the opening packet and full checkpoint. No donor bytes,
mesh suppression, body recipes, original events or game assets are edited.
"""
import argparse
import json
import mmap
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_graph_resource_bank_v1 import ResourceBank
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import scalar,values_by_point
from .external_cs2_upgrader_v1 import wire,source_weapon_events
from .legacy_ready_gun_seed_v1 import ready_gun_seed
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .prove_source_draw_timing_v1 import timing_field
from .source_action_timing_v1 import make_recipe,select_action_clip
from .viewmodel_sync_catalog_v1 import weapon_branches


def transient_bounds(graph,clips,prefix):
    nodes=[n for p,n in zip(graph['m_nodePaths'],graph['m_nodes']) if p.startswith(prefix+'/')
           and n['_class']=='CNmClipNode::CDefinition' and n['m_nDataSlotIdx']>=0]
    io.require(nodes and all(n['m_flSpeedMultiplier']==1 and n['m_nPlayInReverseValueNodeIdx']==-1 for n in nodes),
               'Unmodified compiled opening action clips required')
    return max(clips[graph['m_resources'][n['m_nDataSlotIdx']]]['m_flDuration'] for n in nodes)


def return_bound(graph):
    nodes=graph['m_nodes'];found=[n for p,n in zip(graph['m_nodePaths'],nodes)
                               if p=='actions/Global Transitions/Actions']
    io.require(len(found)==1,'Compiled gun return transition required');transition=found[0]
    if transition['m_nDurationOverrideNodeIdx']==-1:return transition['m_flDuration']
    switch=nodes[transition['m_nDurationOverrideNodeIdx']]
    io.require(switch['_class']=='CNmFloatSwitchNode::CDefinition','Unqualified opening return duration')
    choices=[nodes[switch[key]] for key in ('m_nTrueValueNodeIdx','m_nFalseValueNodeIdx')]
    io.require(all(n['_class']=='CNmConstFloatNode::CDefinition' for n in choices),'Compiled return bounds required')
    return max(n['m_flValue'] for n in choices)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('intents','resource-bank','exporter','vrf-library','out'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--through-tick',type=int,default=61);p.add_argument('--pawn',type=int)
    args=p.parse_args(argv);fresh_directory(args.out)
    ref,source=io.document(args.intents)
    io.require(source['schema']=='legacy-source-action-intents.v1' and source['candidate']
               and pin_demo(source['source']['path'])==source['source']
               and pin_demo(source['candidate']['path'])==source['candidate'],'Unchanged original and base candidate required')
    io.require(2<=args.through_tick<=256,'Bounded opening pilot required')
    bank=ResourceBank(args.resource_bank,exporter=args.exporter,vrf_library=args.vrf_library)
    root=bank.get('animation/graphs/viewmodel/viewmodel.vnmgraph');catalog=weapon_branches(root)['weapons']
    eligible=[];excluded=[]
    seed_tick=min(t for t in source['checkpoints'] if t>0)
    for row in source['opening']:
        if args.pawn is not None and row['actor']['pawn']!=args.pawn:continue
        try:
            io.require(row['weapon'] and row['weapon']['fields'].get('m_iClip1',0)>0,'No loaded opening gun')
            cls=row['weapon']['generation']['class_name'];compact=cls.removeprefix('CWeapon').removeprefix('C').lower()
            names=[name for name in catalog if name[7:].replace('_','')==compact]
            io.require(len(names)==1,'Opening weapon needs explicit item/variant selection');weapon=names[0]
            _,graph,clips=bank.weapon(weapon);_,idle=select_action_clip(graph,clips,'actions/Actions/SM/Idle')
            bounds=dict(max_shoot_duration=transient_bounds(graph,clips,'actions/Attack'),
                        max_draw_duration=transient_bounds(graph,clips,'actions/Actions/SM/Deploying'),
                        return_duration=return_bound(graph),idle_duration=idle['m_flDuration'])
            proof=ready_gun_seed(row,server_tick=source['origin']+seed_tick,interval=source['interval'],**bounds)
            holds=[h for h in source['hold_intervals'] if h['pawn']==row['actor']['pawn']
                   and h['start']<=seed_tick<=h['end'] and h['handle']==row['weapon']['handle']]
            io.require(len(holds)==1 and holds[0]['end']>=args.through_tick,'Opening weapon changes inside the pilot')
            io.require(not any(a['pawn_wire']==row['actor']['pawn_wire'] and a['tick']<=args.through_tick
                               for a in source['actions']),'Opening source action interrupts the static pilot')
            states=[n['m_nNodeIdx'] for path,n in zip(graph['m_nodePaths'],graph['m_nodes']) if path=='actions/Actions']
            io.require(len(states)==1,'One compiled actions state required')
            data=make_recipe(root,graph,weapon,previous=0,current=0,evaluated_states=states,empty_overlay_tracks=True)
            eligible.append(dict(opening=row,weapon=weapon,proof=proof,bounds=bounds,data=data))
        except (ValueError,KeyError) as e:excluded.append(dict(pawn=row['actor']['pawn'],reason=str(e)))
    io.require(eligible,'No source-supported settled opening gun was selected')
    args.out.mkdir();tools=Toolset();source_queries=[]
    source_classes,_=class_and_packet_index(source['source']['path'])
    for item in eligible:
        row=item['opening'];g=row['weapon']['generation'];actor=row['actor']
        for tick in range(seed_tick,args.through_tick+1):
            source_queries.extend([dict(tick=tick,entity_id=actor['pawn'],serial=actor['pawn_wire']>>14,
                class_id=source_classes['CCSPlayerPawn'],field_paths=list(source['source_field_paths']['pawn'].values())),
                dict(tick=tick,entity_id=g['entity'],serial=g['serial'],class_id=g['class_id'],
                     field_paths=list(source['source_field_paths']['weapons'][str(g['class_id'])].values()))])
    query=args.out/'source-guard-query.json';query.write_text(json.dumps(dict(queries=source_queries)))
    raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['source']['path'],str(query)],timeout=120)
    io.require(len(raw)<=16*1024**2,'Bounded prefix source guard required');rows=json.loads(raw)
    ps=values_by_point([r for r in rows if r['class_id']==source_classes['CCSPlayerPawn']],source['source_field_paths']['pawn'])
    for item in eligible:
        opening=item['opening'];g=opening['weapon']['generation'];actor=opening['actor']
        ws=values_by_point([r for r in rows if r['class_id']==g['class_id']],source['source_field_paths']['weapons'][str(g['class_id'])])
        for tick in range(seed_tick,args.through_tick+1):
            observed=dict(opening,pawn_state=ps[tick,actor['pawn'],actor['pawn_wire']>>14],
                weapon=dict(opening['weapon'],fields=ws[tick,g['entity'],g['serial']]))
            io.require(observed['weapon']['fields'].get('m_hOwnerEntity')==actor['pawn_wire']
                       or observed['weapon']['fields'].get('m_hParent')==actor['pawn_wire'],'Source opening owner changed')
            ready_gun_seed(observed,server_tick=source['origin']+tick,interval=source['interval'],**item['bounds'])
    target_classes,_=class_and_packet_index(source['candidate']['path']);pawn_class,timing=timing_field(source['candidate']['path'])
    with Path(source['candidate']['path']).open('rb') as f,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as data:
        labels=sorted({frame[2] for frame in wire.frames(data) if frame[1]&~64 in (7,13) and 0<=frame[2]<=args.through_tick})
    io.require(labels==list(range(args.through_tick+1)),'Every bounded target packet is required')
    discovery=args.out/'target-query.json';discovery.write_text(json.dumps(dict(queries=[dict(tick=2,
        entity_id=i['opening']['weapon']['generation']['entity'],serial=i['opening']['weapon']['generation']['serial'],
        class_id=target_classes[i['opening']['weapon']['generation']['class_name']],field_paths=[]) for i in eligible]
        +[dict(tick=2,entity_id=i['opening']['actor']['pawn'],serial=i['opening']['actor']['pawn_wire']>>14,
               class_id=pawn_class,field_paths=[]) for i in eligible])))
    rows=json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),source['candidate']['path'],str(discovery)],timeout=120))
    writes=[]
    def write(tick,entity,cls,serial,path,value):
        writes.append(dict(tick=tick,entity_index=entity,class_id=cls,serial=serial,field_path=path,value=dict(type='u32',value=value)))
    for item in eligible:
        o=item['opening'];g=o['weapon']['generation'];actor=o['actor']
        active=[r for r in rows if r['entity_id']==actor['pawn'] and r['field_name'].endswith('.m_hActiveWeapon')]
        io.require(len(active)==1 and scalar(active[0]['value'])==o['weapon']['handle'],
                   'Base candidate opening active weapon differs from original source')
        owners=[scalar(r['value']) for r in rows if r['entity_id']==g['entity']
                and r['field_name'].rsplit('.',1)[-1] in ('m_hOwnerEntity','m_hParent')]
        io.require(actor['pawn_wire'] in owners,'Base candidate weapon ownership differs from original source')
        paths={tuple(r['field_path']) for r in rows if r['entity_id']==g['entity'] and r['field_name'].endswith('.m_iWeaponGameplayAnimState')}
        io.require(len(paths)==1,'One actual target gameplay state field required');state_path=list(next(iter(paths)))
        restore_labels=[0]+[t for t in source['checkpoints'] if 0<t<=args.through_tick]
        for tick in restore_labels:
            write(tick,g['entity'],target_classes[g['class_name']],g['serial'],state_path,50)
        for tick in restore_labels:
            write(tick,actor['pawn'],pawn_class,actor['pawn_wire']>>14,timing,len(item['data']))
            for n,value in enumerate(item['data']):write(tick,actor['pawn'],pawn_class,actor['pawn_wire']>>14,timing+[n],value)
    schedule=args.out/'schedule.json';schedule.write_text(json.dumps(dict(writes=writes),indent=2)+'\n')
    output=args.out/'pilot.dem'
    done=subprocess.run([str(tools.tool('schedule-entity-fields')),'--allow-create-writes',source['candidate']['path'],str(schedule),str(output)],capture_output=True,text=True,timeout=180)
    io.require(done.returncode==0,'Opening field writer failed: '+done.stderr[-1000:])
    io.require(source_weapon_events.read_events(output)==source_weapon_events.read_events(Path(source['candidate']['path'])),'Opening pilot changed original events')
    verification=[]
    for item in eligible:
        o=item['opening'];g=o['weapon']['generation'];actor=o['actor']
        paths={tuple(r['field_path']) for r in rows if r['entity_id']==g['entity'] and r['field_name'].endswith('.m_iWeaponGameplayAnimState')}
        for tick in range(seed_tick,args.through_tick+1):
            verification.extend([dict(tick=tick,entity_id=g['entity'],serial=g['serial'],class_id=target_classes[g['class_name']],field_paths=[list(next(iter(paths)))]),
                dict(tick=tick,entity_id=actor['pawn'],serial=actor['pawn_wire']>>14,class_id=pawn_class,
                     field_paths=[timing+[i] for i in range(len(item['data']))])])
    verify_query=args.out/'verify-query.json';verify_query.write_text(json.dumps(dict(queries=verification)))
    verified=json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')),str(output),str(verify_query)],timeout=120))
    for item in eligible:
        actor=item['opening']['actor'];g=item['opening']['weapon']['generation']
        for tick in range(seed_tick,args.through_tick+1):
            state=[r for r in verified if r['tick']==tick and r['entity_id']==g['entity']]
            io.require(len(state)==1 and scalar(state[0]['value'])==50,'An existing delta undid the source idle seed')
            values={r['field_path'][-1]:scalar(r['value']) for r in verified if r['tick']==tick and r['entity_id']==actor['pawn']}
            io.require(bytes(values[i] for i in range(len(item['data'])))==item['data'],'Opening timing changed inside the verified prefix')
    result=dict(schema='source-derived-ready-gun-opening-pilot.v1',producer=io.pin(__file__),intents=ref,
        source=source['source'],base=source['candidate'],output=pin_demo(output),resource_bank=bank.receipt(),
        source_guard_snapshots=(args.through_tick-seed_tick+1)*len(eligible),window=[0,args.through_tick],
        prefix_resident_fields_verified=True,
        actors=[dict(pawn=i['opening']['actor']['pawn'],weapon=i['weapon'],seed=i['proof'],timing_hex=i['data'].hex()) for i in eligible],
        excluded=excluded,schedule=io.pin(schedule),writes=len(writes),events_unchanged=True,
        source_unchanged=pin_demo(source['source']['path'])==source['source'],base_unchanged=pin_demo(source['candidate']['path'])==source['candidate'],
        qualified_beyond_prefix=False,native_qualified=False,conversion_qualified=False,promoted=False,
        limitation='Timing after the bounded prefix is not built. This diagnostic is not a usable whole-match candidate.')
    (args.out/'pilot.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(output=result['output'],actors=result['actors'],writes=len(writes))))


if __name__=='__main__':main()
