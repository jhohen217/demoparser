"""Bind recorded old jump events to exact source controller/pawn generations."""
import argparse
import collections
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .source_state_deltas_v1 import expand
from .source_scene_origin_v1 import origin
from .external_cs2_upgrader_v1 import event_rows
from .demo_file_io_v1 import pin_demo


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('catalog','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args(argv);cr,c=document(a.catalog);io.require(pin_demo(c['source']['path'])==c['source'],'Untouched original source required')
    clocks=[(r['label'],r['server_tick'])for r in c['clock']];by_label=dict(clocks);by_tick={t:label for label,t in clocks};actors={}
    for entry in c['actors']:
        ref,v=document(Path(entry['catalog']['path']));io.require(ref==entry['catalog'],'Original source actor changed')
        actor=entry['actor'];io.require(actor['controller']not in actors,'Unique original controller generation required')
        actors[actor['controller']]=dict(actor=actor,values={label:values for label,_,values in expand(v['records'],clocks)})
    rows=[];counts=collections.Counter()
    for event in event_rows(Path(c['source']['path'])):
        if event['name']!='player_jump':continue
        userid=event['keys']['userid'];io.require(type(userid)is int and userid+1 in actors,'Recorded controller-slot binding required')
        entry=actors[userid+1];actor=entry['actor'];label=event['tick'];io.require(label in by_label,'Jump must have an actual source packet clock')
        now=entry['values'][label];expected=actor['controller']|(actor['controller_serial']<<14)
        io.require(now['m_hController']==expected and now['m_iHealth']>0 and now['m_lifeState']==0,'Exact living source controller/pawn link required')
        before_label=by_tick.get(by_label[label]-1);before=None if before_label is None else entry['values'][before_label]
        rising=None if before is None else origin(now)[2]>origin(before)[2]
        departed=None if before is None else bool(before['m_fFlags']&1)and not bool(now['m_fFlags']&1)
        counts['events']+=1;counts['rising_packet_departures']+=rising is True and departed is True
        rows.append(dict(event=event,actor=actor,server_tick=by_label[label],source_label=label,previous_source_label=before_label,
            recorded_jump_pulse=True,exact_controller_link=True,grounded=bool(now['m_fFlags']&1),previous_grounded=None if before is None else bool(before['m_fFlags']&1),
            rising_packet_height=rising,rising_ground_departure=departed is True and rising is True,
            origin=origin(now),previous_origin=None if before is None else origin(before)))
    io.require(len(rows)==50,'Complete fifty original r22 jump events required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase original jump catalog required')
    result=dict(schema='original-jump-event-catalog.v1',producer=io.pin(__file__),original_catalog=cr,source=c['source'],counts=dict(counts),rows=rows,
        event_identity='Established source event userid+1 selects the controller; its exact serial and resident pawn backlink establish generation,not proximity.',
        role='Explicit recorded accepted-jump events; never synthesized from native poses. Current one-shot body action pulse interpretation has separate static/current native evidence.',
        old_to_current_full_controller_qualified=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),counts=dict(counts))))


if __name__=='__main__':main()
