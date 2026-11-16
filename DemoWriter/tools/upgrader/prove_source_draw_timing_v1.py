"""Reproduce one source-selected draw vector from source signals and assets.

This emits a guarded diagnostic schedule and a proof, never a promoted demo.
An optional prior native schedule is read only after generation, for equality
checking. Its timing bytes are not inputs to the timing builder.
"""
import argparse
import csv
import json
import mmap
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire,payload,one_field,source_weapon_events
from .current_capture_2000935.runtime_weapon_gameplay_wire_DATA_v1 import flattened_DATA,one
from .build_viewmodel_draw_timing_v1 import build_draw_idle_timing
from .viewmodel_sync_catalog_v1 import weapon_branches
from .current_toolset_v1 import Toolset


def interval_from_source(path):
    intervals=[]
    with Path(path).open('rb') as stream,mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        for frame in wire.frames(data):
            kind=frame[1]&~64
            if kind in (7,13):break
            if kind!=8:continue
            for message,body,_,_ in wire.messages(one_field(payload(frame),3)):
                if message!=40:continue
                intervals.extend(struct.unpack('<f',value)[0] for tag,wt,value,_ in wire.fields(body)
                                 if tag==13 and wt==5)
    io.require(len(intervals)==1 and 0<intervals[0]<=.1,'One recorded ServerInfo tick interval required')
    return intervals[0]


def timing_field(path):
    flat=None;classes={}
    with Path(path).open('rb') as stream,mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        for frame in wire.frames(data):
            if frame[1]&~64==4:flat=flattened_DATA(bytes(data[:16])+frame[4])
            if frame[1]&~64==5:
                for _,wt,item,_ in wire.fields(payload(frame)):
                    if wt==2:
                        values={n:v for n,_,v,_ in wire.fields(item)}
                        classes[values[2].decode('ascii')]=values[1]
            if flat is not None and classes:break
    io.require(flat is not None and 'CCSPlayerPawn' in classes,'Actual candidate pawn class and sendtables required')
    def fields(name):
        rows=[s for s in flat['serializers'] if flat['symbols'][one(s,1,0)]==name and one(s,2,0,0)==0]
        io.require(len(rows)==1,'One actual serializer required: '+name)
        indices=[]
        for n,wt,value,_ in wire.fields(rows[0]):
            if n!=3:continue
            if wt==0:indices.append(value)
            elif wt==2:
                at=0
                while at<len(value):index,at=wire.varint(value,at);indices.append(index)
        return [flat['fields'][index] for index in indices]
    parents=[i for i,f in enumerate(fields('CCSPlayerPawn'))
             if one(f,7,0) is not None and flat['symbols'][one(f,7,0)]=='CCSPlayer_WeaponServices']
    children=[i for i,f in enumerate(fields('CCSPlayer_WeaponServices'))
              if flat['symbols'][one(f,2,0)]=='m_networkAnimTiming']
    io.require(len(parents)==len(children)==1,'One typed candidate timing vector path required')
    return classes['CCSPlayerPawn'],[parents[0],children[0]]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--resources',type=Path,required=True)
    p.add_argument('--pawn',type=int,required=True);p.add_argument('--tick',type=int,required=True)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--native-schedule',type=Path)
    args=p.parse_args(argv);fresh_directory(args.out)
    plan_ref,plan=io.document(args.plan)
    io.require(pin_demo(plan['source']['path'])==plan['source'] and
               pin_demo(plan['candidate']['path'])==plan['candidate'],'Source or candidate input changed')
    points=[x for x in plan['points'] if x['pawn']==args.pawn and x['tick']==args.tick]
    io.require(len(points)==1,'One source-audited native probe point required');point=points[0]
    io.require(io.pin(plan['timeline']['path'])==plan['timeline'],'Original source weapon timeline changed')
    with Path(plan['timeline']['path']).open() as stream:
        changes=[r for r in csv.DictReader(stream) if int(r['pawn_entity'])==args.pawn and int(r['tick'])<=args.tick]
    change=changes[-1]
    io.require(int(change['tick'])==point['start'] and int(change['handle'])==point['handle'] and
               change['weapon_class']==point['weapon_class'],'Original source active-weapon transition differs')
    io.require(point['weapon_class'].startswith('CWeapon'),'This proof requires an unambiguous named gun class')
    weapon='weapon_'+point['weapon_class'][7:].lower()
    inputs=[]
    def load(name):
        path=args.resources/name;ref,data=io.document(path);inputs.append(ref);return data
    root=load('viewmodel.vnmgraph_c.json');branch=weapon_branches(root)['weapons'].get(weapon)
    io.require(branch is not None,'Named source weapon lacks a direct installed graph branch')
    graph=load(branch['graph_resource'].rsplit('/',1)[-1]+'_c.json')
    def clip(prefix):
        nodes=[n for i,n in enumerate(graph['m_nodes']) if n['_class']=='CNmClipNode::CDefinition'
               and prefix in graph['m_nodePaths'][i] and n['m_nDataSlotIdx']>=0]
        if prefix=='/SM/Idle/':
            io.require(all(n['m_bAllowLooping'] for n in nodes),'Source idle requires a qualified looping clip')
        selected={graph['m_resources'][n['m_nDataSlotIdx']] for n in nodes}
        io.require(len(selected)==1,'Source variation must select one unambiguous compiled clip')
        name=next(iter(selected));return load(name.rsplit('/',1)[-1]+'_c.json')
    draw=clip('/Deploying/');idle=clip('/SM/Idle/')
    def node(name):
        found=[n for i,n in enumerate(graph['m_nodes']) if graph['m_nodePaths'][i]==name]
        io.require(len(found)==1,'One compiled action node required: '+name);return found[0]
    events=[r for r in source_weapon_events.read_events(Path(plan['source']['path']))
            if point['start']<r['tick']<=args.tick and r['name'] in ('weapon_fire','weapon_reload')]
    io.require(not events,'Other source actions need the general action timing builder')
    interval=interval_from_source(plan['source']['path'])
    top=root['m_nodes'][root['m_nRootNodeIdx']]
    io.require(top['_class']=='CNmSpeedScaleNode::CDefinition' and top['m_flDefaultInputValue']==1 and
               root['m_controlParameterIDs'][top['m_nInputValueNodeIdx']]=='weapon_action_speedscale',
               'Installed root action speed default differs')
    timing,proof=build_draw_idle_timing(root,graph,draw,idle,
        node('actions/Actions/SM/Deploying'),node('actions/Actions/SM/Global Transitions/Idle'),weapon,
        tick=args.tick,first_held_tick=point['start'],interval=interval,action_scale=top['m_flDefaultInputValue'])
    class_id,path=timing_field(plan['candidate']['path'])
    def write(field,value):
        return dict(tick=args.tick,entity_index=args.pawn,class_id=class_id,
                    serial=point['pawn_wire_handle']>>14,field_path=field,value=dict(type='u32',value=value))
    schedule=dict(writes=[write(path,len(timing))]+[write(path+[i],value) for i,value in enumerate(timing)])
    # The entire generated schedule is complete before consulting native output.
    comparison=None
    if args.native_schedule:
        ref,prior=io.document(args.native_schedule)
        comparison=dict(schedule=ref,identical=schedule==prior)
        io.require(comparison['identical'],'Generated schedule differs from the native-tested diagnostic')
    args.out.mkdir();(args.out/'schedule.json').write_text(json.dumps(schedule,indent=2)+'\n')
    code=Path(__file__).parent
    result=dict(schema='source-derived-viewmodel-draw-proof.v1',producer=io.pin(__file__),plan=plan_ref,
        builder_inputs=[io.pin(code/name) for name in ('build_viewmodel_draw_timing_v1.py',
            'viewmodel_sync_catalog_v1.py','network_anim_timing_v1.py')],
        native_schedule_backend=Toolset().receipt(),
        source=plan['source'],candidate=plan['candidate'],timeline=plan['timeline'],source_transition=change,
        original_actions_in_draw_window=events,resources=inputs,proof=proof,payload_hex=timing.hex(),
        schedule=io.pin(args.out/'schedule.json'),native_equality=comparison,
        original_source_unchanged=pin_demo(plan['source']['path'])==plan['source'],
        candidate_unchanged=pin_demo(plan['candidate']['path'])==plan['candidate'],
        full_action_timeline_qualified=False,conversion_qualified=False,promoted=False)
    (args.out/'proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(output=str(args.out),payload=timing.hex(),native_schedule_identical=comparison)))


if __name__=='__main__':main()
