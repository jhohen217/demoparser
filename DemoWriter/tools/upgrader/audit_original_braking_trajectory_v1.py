"""Read original source trajectory and ground flags around a braking seam.

Position-derived steps are not recorded physical velocity or a collision
normal. Plateaus are retained as facts; contact remains a hypothesis.
"""
import argparse
import collections
import json
import math
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .current_toolset_v1 import Toolset
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import packet_server_clock,motion_value
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire
from .source_scene_origin_v1 import origin,FIELDS


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--source',type=Path,required=True);parser.add_argument('--pawn',type=int,required=True);parser.add_argument('--wire',type=int,required=True)
    parser.add_argument('--first',type=int,required=True);parser.add_argument('--last',type=int,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv);io.require(args.wire&0x3fff==args.pawn and 2<=args.first<args.last<=16384,'Bounded exact original pawn required')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase source trajectory required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    source=pin_demo(args.source);data=args.source.read_bytes();cid=class_id(data,'CCSPlayerPawn');frames=wire.frames(data)
    labels=sorted({f[2]for f in frames if f[1]&~64 in(7,13)and args.first<=f[2]<=args.last});checkpoints={f[2]for f in frames if f[1]&~64==13}
    clock={label:tick for tick,label in packet_server_clock(data,labels).items()};tools=Toolset();query=args.out.with_suffix('.temporary-query.json');io.require(not query.exists(),'Fresh original query required')
    definitions=[];duplicates=[]
    def fields(items):
        definitions.append(items)
        with query.open('w'if query.exists()else'x',encoding='utf8')as f:json.dump(dict(queries=items),f)
        raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),str(args.source),str(query)],timeout=180);io.require(len(raw)<16*1024**2,'Bounded original fields required')
        rows,repeat=reconcile(json.loads(raw),checkpoints);duplicates.extend(repeat);return rows
    def q(t,paths):return dict(tick=t,entity_id=args.pawn,serial=args.wire>>14,class_id=cid,field_paths=paths)
    seed=fields([q(labels[0],[])]);names=(*FIELDS,'m_angRotation','m_angEyeAngles','m_fFlags','m_iHealth');paths={}
    for name in names:
        matches=[r for r in seed if r['field_name'].rsplit('.',1)[-1]==name and
            ('.CBodyComponent'in r['field_name'])==(name in FIELDS or name=='m_angRotation')]
        io.require(len(matches)==1,'Unique original component field required: '+name);paths[name]=matches[0]['field_path']
    by_path={tuple(v):k for k,v in paths.items()};values=collections.defaultdict(dict)
    for row in fields([q(t,list(paths.values()))for t in labels]):
        name=by_path.get(tuple(row['field_path']));io.require(name is not None and row['tick']in labels and name not in values[row['tick']]
            and row['entity_id']==args.pawn and row['serial']==args.wire>>14 and row['class_id']==cid,'Exact original generation and field required')
        values[row['tick']][name]=motion_value(name,row['value'])
    io.require(set(values)==set(labels)and all(set(v)==set(names)for v in values.values()),'Every original position/angle/ground/life value required')
    rows=[];events=[]
    for label in labels:
        fields_at=values[label];position=origin(fields_at);row=dict(label=label,server_tick=clock[label],fields=fields_at,position=position)
        if rows:
            previous=rows[-1];elapsed=clock[label]-previous['server_tick'];delta=[b-a for a,b in zip(previous['position'],position)]
            io.require(elapsed>0,'Ordered actual source clocks required');row.update(previous_label=previous['label'],elapsed_source_ticks=elapsed,
                position_delta=delta,planar_displacement_per_source_tick=math.hypot(*delta[:2])/elapsed)
            was,now=bool(previous['fields']['m_fFlags']&1),bool(fields_at['m_fFlags']&1)
            if was!=now:events.append(dict(kind='observed_landing'if now else'observed_takeoff',label=label,server_tick=clock[label],position=position))
        rows.append(row)
    io.require(pin_demo(args.source)==source,'Original source changed');tools.check_unchanged()
    result=dict(schema='original-braking-trajectory.v1',producer=io.pin(__file__),source=source,pawn=args.pawn,pawn_wire_handle=args.wire,class_id=cid,
        field_paths=paths,query_definitions=definitions,identical_checkpoint_fields=duplicates,rows=rows,ground_transitions=events,toolset=tools.receipt(),
        all_requested_packet_values_present=True,position_derived_velocity_is_not_physical_velocity=True,collision_proved=False,native_pose_values_used=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    io.ordinary_path(query,(io.SCRATCH,));subprocess.run(['powershell.exe','-NoProfile','-Command',
        '$p=$env:BRAKING_ORIGINAL_QUERY; $h=[IO.File]::Open($p,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::None); $h.Dispose(); Remove-Item -LiteralPath $p -ErrorAction Stop'],
        env={**os.environ,'BRAKING_ORIGINAL_QUERY':str(query)},check=True,capture_output=True)
    print(json.dumps(dict(report=io.pin(args.out),packets=len(rows),transitions=events,last_positions=[dict(label=r['label'],position=r['position'],step=r.get('planar_displacement_per_source_tick'))for r in rows[-6:]])))


if __name__=='__main__':main()
