"""Inspect complete recorded Aim inputs beside their original source angles.

This locates missing reference contexts. It neither timestamps bone evaluation
nor changes eligibility, thresholds, candidate fields or failed comparisons.
"""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import subprocess

from .component_seam_dataset_v1 import load_audit
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .task_resource_index_map_v1 import ResourceIndexMap
from .animtask_context_codec_2000943_v1 import decode
from .source_aim_values_v1 import source_angles


def direction(yaw,pitch):
    y,p=math.radians(yaw),math.radians(pitch)
    return math.cos(p)*math.cos(y),math.cos(p)*math.sin(y),-math.sin(p)


def angular_step(a,b):
    cross=(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
    return math.degrees(math.atan2(math.sqrt(sum(v*v for v in cross)),sum(x*y for x,y in zip(a,b))))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--audit',type=Path,required=True);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase input-motion report required');io.ordinary_path(args.out.parent,(io.SCRATCH,))
    ar,audit,native=load_audit(args.audit);tools=Toolset();mapping=ResourceIndexMap.current()
    observed={}
    for row in audit['rows']:
        wire=row['graph_fields']['_observed_recipe_wire'];label=row['source_body_snapshot_label']
        if label in observed:
            io.require(observed[label]['graph_fields']['_observed_recipe_wire']==wire,'One exact packet recipe required')
        else:observed[label]=row
    raw=args.out.with_suffix('.temporary.csv');rows=[];cleanup=None
    try:
        io.require(not raw.exists(),'Fresh temporary topology export required')
        subprocess.run([str(tools.tool('demo-writer')),'pose',audit['candidate']['path'],'--entity',str(next(iter(observed.values()))['pawn']),
                        '--from',str(min(observed)),'--to',str(max(observed)),'--output',str(raw)],
                       check=True,capture_output=True,timeout=120)
        with raw.open(newline='')as stream:exported={int(r['tick']):r for r in csv.DictReader(stream) if int(r['tick']) in observed}
        io.require(set(exported)==set(observed),'Every observed packet topology required')
        for label,row in sorted(observed.items()):
            wire=row['graph_fields']['_observed_recipe_wire'];source=exported[label]
            data=bytes(int(source['b'+str(i)])for i in range(int(source['payload_len'])))
            io.require(data.hex()==wire['data_hex'] and int(source['slot'])==wire['active_slot'],
                       'Full source vector must match independently bound native recipe')
            version=wire['version'];context=dict(mapping.context(2 if version&0xffff==2 else version),recipe_version=version)
            decoded=decode(bytes.fromhex(source['topology_hex']),data,context)
            aims=[t for t in decoded['tasks']if t['type_id']==14]
            io.require(len(aims)==1,'Exactly one supported Aim task required')
            prefix=f"task{aims[0]['index']}.aim."
            fields={f['name'][len(prefix):]:f['raw']for f in decoded['payload']['fields']if f['name'].startswith(prefix)}
            motion=row['source_motion'];expected=source_angles(motion['m_angEyeAngles'],motion['m_angRotation'])
            yaw=fields['member74.raw16']/65535*180-90;pitch=fields['member78.raw16']/65535*180-90
            result=dict(packet_label=label,readhead_label=row['demo_label'],server_tick=row['source_body_packet_server_tick']
                        if 'source_body_packet_server_tick'in row else None,
                        recipe_version=version,aim_fields=fields,yaw=yaw,pitch=pitch,
                        source_relative_yaw=expected['yaw'],source_pitch=expected['pitch'],
                        yaw_raw_difference=fields['member74.raw16']-expected['member74_raw16'],
                        pitch_raw_difference=fields['member78.raw16']-expected['member78_raw16'])
            if rows:
                previous=rows[-1]
                result['previous_packet_label']=previous['packet_label']
                result['direction_step_degrees']=angular_step(direction(previous['yaw'],previous['pitch']),direction(yaw,pitch))
            rows.append(result)
        cleanup=io.pin(raw)
    finally:
        if raw.exists():
            io.ordinary_path(raw,(io.SCRATCH,))
            subprocess.run(['powershell.exe','-NoProfile','-Command','Remove-Item -LiteralPath $env:AIM_MOTION_TEMP -ErrorAction Stop'],
                           env={**os.environ,'AIM_MOTION_TEMP':str(raw)},check=True,capture_output=True)
    tools.check_unchanged();io.require(io.pin(args.audit)==ar,'Audited input changed')
    summary=dict(rows=len(rows),yaw_range=[min(r['yaw']for r in rows),max(r['yaw']for r in rows)],
        maximum_source_yaw_raw_difference=max(abs(r['yaw_raw_difference'])for r in rows),
        maximum_source_pitch_raw_difference=max(abs(r['pitch_raw_difference'])for r in rows))
    result=dict(schema='recorded-aim-input-motion.v1',producer=io.pin(__file__),audit=ar,resource_map=mapping.reference,
        codec=io.pin(Path(decode.__code__.co_filename)),source_angle_mapping=io.pin(Path(source_angles.__code__.co_filename)),
        tools=tools.receipt(),rows=rows,summary=summary,retired_temporary=cleanup,
        thresholds_changed=False,bone_evaluation_time_qualified=False,conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),summary=summary)))
    return 0


if __name__=='__main__':raise SystemExit(main())
