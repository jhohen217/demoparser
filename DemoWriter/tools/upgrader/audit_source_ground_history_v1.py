"""Read original packet ground/life history without native pose conditioning.

Landing means an observed airborne-to-grounded source publication. It does
not establish a physics contact/subtick or an animation-clip start time.
All requested recorded packets and typed fields remain accounted for.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import packet_server_clock,resident_path
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire

FIELDS={'m_fFlags':'U32','m_hGroundEntity':'U32','m_iHealth':'I32','m_lifeState':'U32'}


def packet_domains(frames,first,last):
    labels=set();checkpoints=set()
    for frame in frames:
        kind=frame[1]&~64
        if kind==13:checkpoints.add(frame[2])
        if kind in(7,13)and first<=frame[2]<=last:labels.add(frame[2])
    return sorted(labels),checkpoints


def transitions(points):
    """Never count respawn/death or a first airborne observation as takeoff."""
    events=[];takeoff=None
    for before,after in zip(points,points[1:]):
        old_label,old_tick,old_flags,_,old_health,old_life=before
        label,tick,flags,_,health,life=after
        same_life=old_life==life==0 and old_health==health and health>0
        if not same_life:
            takeoff=None
            continue
        if old_flags&1 and not flags&1:
            takeoff=dict(label=label,server_tick=tick)
            events.append(dict(kind='observed_takeoff',**takeoff,previous_label=old_label,previous_server_tick=old_tick))
        elif not old_flags&1 and flags&1:
            events.append(dict(kind='observed_landing',label=label,server_tick=tick,
                previous_label=old_label,previous_server_tick=old_tick,
                takeoff=takeoff,observed_airborne_server_ticks=None if takeoff is None else tick-takeoff['server_tick']))
            takeoff=None
    return events


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--demo',type=Path,required=True)
    p.add_argument('--pawn',type=int,required=True);p.add_argument('--wire',type=int,required=True)
    p.add_argument('--first',type=int,default=2);p.add_argument('--last',type=int,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(2<=a.first<=a.last<=16384 and a.wire&0x3fff==a.pawn,'Bounded exact-generation source interval required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase ground-history directory required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));source=pin_demo(a.demo);data=a.demo.read_bytes()
    cid=class_id(data,'CCSPlayerPawn')
    labels,checkpoints=packet_domains(wire.frames(data),a.first,a.last)
    clock=packet_server_clock(data,labels)
    by_label={label:tick for tick,label in clock.items()}
    io.require(labels and set(by_label)==set(labels),'Every selected explicit packet clock required')
    a.out.mkdir();query_path=a.out/'temporary-query.json';tools=Toolset();queries=[];duplicates=[]
    def fields(items,phase):
        raw_query=json.dumps(dict(queries=items),separators=(',',':')).encode('utf8')
        query_path.write_bytes(raw_query)
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(a.demo),str(query_path)],timeout=180)
        io.require(len(raw)<16*1024**2,'Bounded exact source field response required')
        rows,evidence=reconcile(json.loads(raw),checkpoints)
        duplicates.extend(dict(phase=phase,**e)for e in evidence)
        queries.append(dict(phase=phase,query_count=len(items),query_sha256=hashlib.sha256(raw_query).hexdigest().upper()))
        return rows
    def query(label,paths):
        return dict(tick=label,entity_id=a.pawn,serial=a.wire>>14,class_id=cid,field_paths=paths)
    seed=fields([query(labels[0],[])],'schema-seed')
    paths={name:resident_path(seed,name)for name in FIELDS};names={tuple(path):name for name,path in paths.items()}
    values={}
    for start in range(0,len(labels),512):
        selected=labels[start:start+512]
        for row in fields([query(label,list(paths.values()))for label in selected],str(start)):
            name=names.get(tuple(row['field_path']));key=row['tick'],name
            io.require(name is not None and key not in values and row['tick']in selected and
                row['entity_id']==a.pawn and row['serial']==a.wire>>14 and row['class_id']==cid,
                'One exact-generation typed source value per field/packet required')
            value=row['value'];prefix=FIELDS[name]+'('
            io.require(value.startswith(prefix)and value.endswith(')'),'Exact original ground/life primitive required')
            values[key]=int(value[len(prefix):-1])
    io.require(set(values)=={(label,name)for label in labels for name in FIELDS},'Every original packet/field required')
    points=[[label,by_label[label],*[values[label,name]for name in FIELDS]]for label in labels]
    result=dict(schema='original-source-ground-history.v1',producer=io.pin(__file__),source=source,
        pawn=a.pawn,pawn_wire_handle=a.wire,class_id=cid,field_paths=paths,queries=queries,
        point_fields=['packet_label','server_tick',*FIELDS],points=points,events=transitions(points),
        checkpoint_identical_duplicates=duplicates,all_requested_packets_present=True,
        source_clock_added_offset=0,native_pose_inputs_used=False,physical_contact_tick_qualified=False,
        animation_clip_start_time_qualified=False,conversion_qualified=False,toolset=tools.receipt())
    tools.check_unchanged();io.require(pin_demo(a.demo)==source,'Original source changed')
    out=a.out/'result.json'
    with out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,separators=(',',':'));f.write('\n')
    io.ordinary_path(query_path,(a.out,))
    subprocess.run(['powershell.exe','-NoProfile','-Command',
        '$p=$env:GROUND_HISTORY_QUERY; $f=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $f.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop'],
        env={**os.environ,'GROUND_HISTORY_QUERY':str(query_path)},capture_output=True,check=True)
    print(json.dumps(dict(report=io.pin(out),packets=len(points),events=result['events'])))


if __name__=='__main__':main()
