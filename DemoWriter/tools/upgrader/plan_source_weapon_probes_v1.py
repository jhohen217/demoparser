"""Build source-verified native probes for every recorded weapon group and player.

No rendering or native qualification is implied. Full field dumps stay in memory;
only the compact timeline, selected field evidence and reproducible plan survive.
"""
import argparse
import bisect
import collections
import csv
import json
import mmap
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import wire,payload


def class_and_packet_index(path, *, include_opening_checkpoint=False):
    classes={};packets=set()
    # Typed readers can opt into a saved round's restore-only label.
    starts = (7, 13) if include_opening_checkpoint else (7,)
    with Path(path).open('rb') as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        for frame in wire.frames(data):
            kind=frame[1]&~64
            if (kind in starts and frame[2] == 1) or (kind in (7, 13) and 2 <= frame[2] < 1_000_000):
                packets.add(frame[2])
            if kind==5:
                for _,wt,item,_ in wire.fields(payload(frame)):
                    if wt!=2:continue
                    fields={n:v for n,_,v,_ in wire.fields(item)}
                    name=fields[2].decode('ascii')
                    io.require(name not in classes,'Duplicate recorded class name')
                    classes[name]=fields[1]
    io.require(classes and packets,'Recorded classes and packet snapshots required')
    return classes,sorted(packets)


def scalar(value):
    io.require(value.startswith(('U32(','I32(','U64(')) and value.endswith(')'), 'Typed integer field required')
    return int(value[value.index('(')+1:-1])


def field_paths(rows,names):
    result={}
    for name in names:
        matches={tuple(r['field_path']) for r in rows if r['field_name'].endswith('.'+name)}
        io.require(len(matches)==1,'Unique resident probe field required: '+name)
        result[name]=list(next(iter(matches)))
    return result


def choose_points(rows,roster,last_tick):
    """Greedily cover classes, all source players, and match thirds."""
    pending={('group',r['weapon_class'],r['subclass']) for r in rows}
    pending|={('pawn',r['pawn']) for r in roster}
    pending|={('third',i) for i in range(3)}
    result=[]
    def covers(row):return {('group',row['weapon_class'],row['subclass']),('pawn',row['pawn']),
                            ('third',min(2,row['tick']*3//(last_tick+1)))}
    while pending:
        candidates=[r for r in rows if covers(r)&pending]
        io.require(candidates,'No living held source window covers: '+str(sorted(pending,key=str)))
        best=max(candidates,key=lambda r:(len(covers(r)&pending),r['end']-r['start'],-r['tick']))
        result.append(best);pending-=covers(best)
    io.require(len(result)<=max(96,len(roster)*2),'Source probe selection exceeds the native observation budget')
    return sorted(result,key=lambda r:r['tick'])


def main(argv=None):
    from .dockcase_output_path_v1 import fresh_directory
    from .extract_legacy_action_intents_v1 import generation_spans
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args(argv)
    fresh_directory(args.out);args.out.mkdir()
    source=pin_demo(args.source);candidate=pin_demo(args.candidate);tools=Toolset()
    source_classes,packets=class_and_packet_index(args.source);candidate_classes,_=class_and_packet_index(args.candidate)
    last=packets[-1]
    raw=subprocess.check_output([str(tools.tool('inspect-entity-events')),str(args.source)],timeout=240)
    io.require(len(raw)<64*1024**2,'Bounded source lifecycle export required')
    events=json.loads(raw);seed_tick=packets[bisect.bisect_left(packets,min(3841,last))]
    life_by_entity=collections.defaultdict(list)
    for event in events:life_by_entity[event['entity']].append(event)
    ctrl_spans=generation_spans(life_by_entity,'CCSPlayerController',packets)
    pawn_spans=generation_spans(life_by_entity,'CCSPlayerPawn',packets)
    io.require(ctrl_spans and pawn_spans,'Source player controllers and pawns required')
    query=args.out/'probe-queries.json'
    def audit(demo,queries):
        if not queries:return []
        query.write_text(json.dumps(dict(queries=queries)))
        data=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(demo),str(query)],timeout=240)
        io.require(len(data)<32*1024**2,'Bounded source probe field evidence required')
        return json.loads(data)
    def request(tick,entity,serial,cls,paths=()):
        return dict(tick=tick,entity_id=entity,serial=serial,class_id=cls,field_paths=list(paths))
    ctrl_ticks=sorted({s['first_tick'] for s in ctrl_spans.values()}|{s['first_tick'] for s in pawn_spans.values()})
    ctrl_queries=[request(t,s['entity'],s['serial'],s['class_id'])
                  for t in ctrl_ticks for s in ctrl_spans.values() if s['first_tick']<=t<=s['last_tick']]
    source_controller_rows=audit(args.source,ctrl_queries)
    by_ctrl_pt=collections.defaultdict(dict)
    for row in source_controller_rows:
        by_ctrl_pt[row['tick'],row['entity_id'],row['serial']][row['field_name'].rsplit('.',1)[-1]]=row
    pawn_init_rows=audit(args.source,[request(s['first_tick'],s['entity'],s['serial'],s['class_id'])
                                      for s in pawn_spans.values()])
    by_pawn_pt=collections.defaultdict(dict)
    for row in pawn_init_rows:
        by_pawn_pt[row['tick'],row['entity_id'],row['serial']][row['field_name'].rsplit('.',1)[-1]]=row
    roster=[]
    for (p_ent,p_ser),p_span in sorted(pawn_spans.items(),key=lambda kv:(kv[1]['first_tick'],kv[0][0],kv[0][1])):
        t0=p_span['first_tick'];p_wire=p_ent|(p_ser<<14)
        p_vals=by_pawn_pt.get((t0,p_ent,p_ser),{})
        h_ctrl=scalar(p_vals['m_hController']['value']) if 'm_hController' in p_vals and p_vals['m_hController']['value']!='<absent/default>' else 0xffffff
        c_key=None
        if h_ctrl!=0xffffff:
            cand=(t0,h_ctrl&0x3fff,h_ctrl>>14)
            if cand in by_ctrl_pt:c_key=cand
        if c_key is None:
            for (qt,c_ent,c_ser),vals in by_ctrl_pt.items():
                if qt!=t0:continue
                hp=vals.get('m_hPlayerPawn',{}).get('value','<absent/default>')
                if hp!='<absent/default>' and scalar(hp)==p_wire:
                    c_key=(qt,c_ent,c_ser);break
        io.require(c_key is not None,'Controller player handle has no exact pawn create')
        values=by_ctrl_pt[c_key]
        steam_val=values['m_steamID']['value']
        steam=0 if steam_val=='<absent/default>' else scalar(steam_val)
        text=values.get('m_iszPlayerName',{}).get('value','')
        name=json.loads(text[7:-1]) if text.startswith('String(') else f'player_{c_key[1]}'
        if not name:name=f'player_{c_key[1]}'
        roster.append(dict(pawn=p_ent,pawn_wire_handle=p_wire,player=name,
                           controller=c_key[1],controller_serial=c_key[2],steam_id=str(steam),
                           first_tick=p_span['first_tick'],last_tick=p_span['last_tick']))
    io.require(len(roster)>=1 and len({r['pawn_wire_handle'] for r in roster})==len(roster),
               'Distinct source player generations required')
    for t in {r['first_tick'] for r in roster}:
        io.require(sum(1 for r in roster if r['first_tick']<=t<=r['last_tick'])<=64,'Concurrent player count exceeds 64')
    roster_by_wire={r['pawn_wire_handle']:r for r in roster}
    by_pawn_entity=collections.defaultdict(list)
    for r in roster:by_pawn_entity[r['pawn']].append(r)
    def actor_at(pawn_ent,tick):
        for r in by_pawn_entity.get(pawn_ent,()):
            if r['first_tick']<=tick<=r['last_tick']:return r
        return None
    timeline=args.out/'weapon-timeline.csv'
    subprocess.run([str(tools.tool('demo-writer')),'weapon-timeline',str(args.source),'--output',str(timeline)],
                   check=True,capture_output=True,timeout=240)
    histories=collections.defaultdict(dict)
    with timeline.open(newline='') as stream:
        for row in csv.DictReader(stream):
            tick=int(row['tick']);pawn_ent=int(row['pawn_entity'])
            if tick>=1:
                actor=actor_at(pawn_ent,tick)
                if actor is not None:
                    io.require(row['resolution']=='exact_handle' or int(row['handle'])==0xffffff,
                               'An unresolved nonempty active handle needs separate source classification')
                    histories[actor['pawn_wire_handle']][tick]=row
    intervals=collections.defaultdict(list)
    for p_wire,history in histories.items():
        actor=roster_by_wire[p_wire];ordered=sorted(history.items())
        for i,(start,row) in enumerate(ordered):
            end=min(ordered[i+1][0]-1 if i+1<len(ordered) else actor['last_tick'],actor['last_tick'])
            if not row['weapon_class'] or not row['subclass_id'] or row['resolution']!='exact_handle':continue
            at=bisect.bisect_left(packets,(max(start,2)+end)//2)
            if start>end or at==len(packets) or not start<=packets[at]<=end:continue
            intervals[row['weapon_class'],int(row['subclass_id'])].append(dict(pawn=actor['pawn'],
                pawn_wire_handle=p_wire,tick=packets[at],start=start,end=end,
                handle=int(row['handle']),weapon_class=row['weapon_class'],subclass=int(row['subclass_id'])))
    proposed=[]
    for rows in intervals.values():proposed.extend(sorted(rows,key=lambda r:r['end']-r['start'],reverse=True)[:4])
    # Preserve roster/time coverage even when the rare weapon groups cluster.
    for p_wire in roster_by_wire:
        for third in range(3):
            rows=[r for group in intervals.values() for r in group
                  if r['pawn_wire_handle']==p_wire and min(2,r['tick']*3//(last+1))==third]
            proposed.extend(sorted(rows,key=lambda r:r['end']-r['start'],reverse=True)[:2])
    proposed=list({(r['pawn_wire_handle'],r['tick']):r for r in proposed}.values())
    io.require(0<len(proposed)<=max(256,len(roster)*6),'Bounded source interval candidates required')
    names=['m_iHealth','m_lifeState','m_hActiveWeapon','m_fFlags'];states={};fields_evidence={}
    seed=next((r for r in roster if r['first_tick']<=seed_tick<=r['last_tick']),roster[0])
    disc_tick=seed_tick if seed['first_tick']<=seed_tick<=seed['last_tick'] else seed['first_tick']
    for role,demo,classes in [('source',args.source,source_classes),('candidate',args.candidate,candidate_classes)]:
        seed_rows=audit(demo,[request(disc_tick,seed['pawn'],seed['pawn_wire_handle']>>14,classes['CCSPlayerPawn'])])
        paths=field_paths(seed_rows,names)
        rows=audit(demo,[request(r['tick'],r['pawn'],r['pawn_wire_handle']>>14,
                                 classes['CCSPlayerPawn'],paths.values()) for r in proposed])
        lookup=collections.defaultdict(dict)
        for row in rows:lookup[row['tick'],row['entity_id'],row['serial']][row['field_name'].rsplit('.',1)[-1]]=scalar(row['value'])
        io.require(len(lookup)==len(proposed) and all(set(v)==set(names) for v in lookup.values()),'Complete probe field evidence required')
        states[role]=lookup;fields_evidence[role]=rows
    eligible=[];excluded=[]
    for row in proposed:
        p_wire=row['pawn_wire_handle'];key=row['tick'],row['pawn'],p_wire>>14
        a,b=states['source'][key],states['candidate'][key]
        io.require(a==b,'Source/candidate probe state changed: '+str(key))
        if not (0<a['m_iHealth']<=100 and a['m_lifeState']==0 and a['m_hActiveWeapon']==row['handle']):
            excluded.append(dict(**row,source_snapshot=a));continue
        eligible.append(dict(**row,player=roster_by_wire[p_wire]['player'],
                             source_snapshot=a,candidate_snapshot=b))
    expected=set(intervals);actual={(r['weapon_class'],r['subclass']) for r in eligible}
    io.require(actual==expected,'Unplanned source weapon groups: '+str(expected-actual))
    eligible_pawns={r['pawn'] for r in eligible}
    eligible_roster=[]
    seen_pawns=set()
    for r in roster:
        if r['pawn'] in eligible_pawns and r['pawn'] not in seen_pawns:
            seen_pawns.add(r['pawn']);eligible_roster.append(r)
    points=choose_points(eligible,eligible_roster,last)
    unrepresented=[r['pawn_wire_handle'] for r in roster if r['pawn'] not in eligible_pawns]
    for role,rows in fields_evidence.items():(args.out/(role+'-selected-field-evidence.json')).write_text(json.dumps(rows,indent=2)+'\n')
    tools.check_unchanged();io.require(pin_demo(args.source)==source and pin_demo(args.candidate)==candidate,'Probe inputs changed')
    result=dict(schema='source-derived-native-weapon-probe-windows.v1',producer=io.pin(__file__),source=source,candidate=candidate,
        timeline=io.pin(timeline),toolset=tools.receipt(),source_last_packet_label=last,roster=roster,
        selection='all_source_points',source_class_subclass_groups=len(expected),covered_groups=len(actual),
        points=points,unplanned_groups=[],excluded=excluded,unrepresented_pawns=unrepresented,
        planned_pawns=sorted({r['pawn'] for r in points}),planned_match_thirds=sorted({min(2,r['tick']*3//(last+1)) for r in points}),
        limits='Source/candidate exact-lifetime health, life state, flags and active-weapon equality. Native subclass, body/weapon model, attachment, HUD and presentation checks remain separate.',
        frames_saved=0,conversion_qualified=False,promoted=False)
    (args.out/'plan.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(dict(plan=str(args.out/'plan.json'),groups=len(expected),points=len(points),pawns=result['planned_pawns'],thirds=result['planned_match_thirds'])))
    return 0


if __name__=='__main__':raise SystemExit(main())
