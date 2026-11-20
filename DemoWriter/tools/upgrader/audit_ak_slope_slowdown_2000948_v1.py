"""Match stock AK slowdown recipes using source packet motion on the Nuke ramp."""

import argparse
import csv
import math
from pathlib import Path
import subprocess

from .apply_grounded_fade_cohort_v1 import dump
from .audit_awp_braking_control_2000948_v1 import VERSION, angle_error, position, recipe
from .audit_running_pose_v1 import packet_server_clock
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_capture_2000939.record_ak_slope_slowdown_2000948_v1 import source_target
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


LIMITS = dict(speeds_rms=15,post_speed_max_error=8,heading_max_error=12,eye_span=2,
              grade_max_error=.06,body_yaw_max_error=6,cut_xy=16,cut_z=5)
OFFSETS = range(-3,4)


def velocity_profile(velocity, yaw):
    x,y,z = velocity
    speed = math.hypot(x,y)
    io.require(speed>0, 'A moving profile is required')
    relative = (math.degrees(math.atan2(y,x))-yaw+180)%360-180
    return dict(speed=speed,heading=relative,grade=z/speed)


def inspect_case(case, rows, clock, target, context, mapping):
    if case.get('refusal'):
        return dict(case=case['case'],refusal=case['refusal'],cuts=[])
    anchor = target['origin']
    usable = {}
    for tick in range(case['settled']['tick'],case['finish_clock']+1):
        row = rows.get(clock.get(tick))
        if (row and row['life_state']=='0' and int(row['flags'] or 0)&1 and
                row['duck_amount']=='0.000' and row['active_weapon_handle']==str(case['settled']['handle'])):
            usable[tick] = position(row,anchor)
    velocities = {t:[64*(x-y) for x,y in zip(point,usable[t-1],strict=True)]
                  for t,point in usable.items() if t-1 in usable}
    source = {r['tick']-target['cut']:r for r in target['samples']}
    cuts = []
    for t in sorted(velocities):
        if not all(t+i in velocities for i in OFFSETS) or min(math.hypot(*velocities[t+i][:2]) for i in OFFSETS)<70:
            continue
        trial = {i:rows[clock[t+i]] for i in OFFSETS}
        if any(row['walking'] != str(int(i>=0)) for i,row in trial.items()):
            continue
        actual = {i:velocity_profile(velocities[t+i],float(row['eye_yaw'])) for i,row in trial.items()}
        goal = {i:velocity_profile(source[i]['velocity'],source[i]['view'][1]) for i in OFFSETS}
        differences = [abs(actual[i]['speed']-goal[i]['speed']) for i in OFFSETS]
        errors = dict(speeds_rms=math.sqrt(sum(x*x for x in differences)/len(differences)),
                      post_speed_max_error=max(differences[3:]),
                      heading_max_error=max(angle_error(actual[i]['heading'],goal[i]['heading']) for i in OFFSETS),
                      eye_span=max(angle_error(float(r['eye_yaw']),float(trial[-3]['eye_yaw'])) for r in trial.values()),
                      grade_max_error=max(abs(actual[i]['grade']-goal[i]['grade']) for i in OFFSETS),
                      body_yaw_max_error=max(angle_error(float(r['body_yaw']),source[i]['body'][1]) for i,r in trial.items()),
                      cut_xy=math.dist(usable[t][:2],anchor[:2]),cut_z=abs(usable[t][2]-anchor[2]))
        outside = [name for name,limit in LIMITS.items() if errors[name]>limit]
        response = [dict(offset=i,label=clock[t+i],origin=usable[t+i],velocity=velocities[t+i],
                         walking=trial[i]['walking']=='1',recipe=recipe(trial[i],context,mapping)) for i in OFFSETS]
        cuts.append(dict(label=clock[t],server_tick=t,errors=errors,outside_limits=outside,
                         matched=not outside,response=response))
    return dict(case=case['case'],usable_labels=len(usable),cuts=cuts)


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--control',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    ref, control = document(args.control)
    source_ref,target = source_target(Path(control['ak_slope_source']['path']))
    demo = pin_demo(control['recorded_demo']['path'])
    io.require(control['state']=='observations_collected' and control['recording_kind']=='sourcetv' and
               control['owned_process_closed'] and control['process_exit_code']==control['frames_saved']==0 and
               control['runtime_unchanged'] and control['sources_unchanged'] and not control['dll_injection'] and
               control['process_memory_writes']==0 and control['modules']['client.dll']['sha256']==CLIENT_SHA and
               demo == control['recorded_demo'] and source_ref == control['ak_slope_source'] and
               target == control['ak_slope_target'] and control['requested_weapons']==['ak47'],
               'Closed exact-build AK SourceTV recording with exact source input required')
    data = Path(demo['path']).read_bytes()
    labels = {f[2] for f in wire.frames(data) if f[1]&~64 in (7,13) and 0<f[2]<0xffffffff}
    io.require(labels and max(labels)<8192, 'Bounded stock control recording required')
    clock = packet_server_clock(data,labels)
    tools = Toolset()
    resource_ref,resources = document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(resources)
    context = dict(mapping.context(VERSION),recipe_version=VERSION)
    args.out.mkdir()
    export = args.out/'temporary-pose.csv'
    command = [str(tools.tool('demo-writer')),'pose',demo['path'],'--entity',str(control['local_player']['pawn_index']),
               '--from','1','--to',str(max(labels)),'--output',str(export)]
    subprocess.run(command,check=True,capture_output=True,timeout=120)
    with export.open(newline='',encoding='utf8') as stream:
        rows = {int(r['tick']):r for r in csv.DictReader(stream)}
    cases = [inspect_case(c,rows,clock,target,context,mapping) for c in control['ak_slope_cases']]
    tools.check_unchanged()
    io.require(pin_demo(demo['path'])==demo and io.pin(args.control)==ref and io.pin(DEFAULT_PROFILE)==resource_ref,
               'Stock selection input changed')
    print(dump(args.out/'result.json',dict(schema='stock-ak-slope-slowdown-selection.v1',producer=io.pin(__file__),
          control=ref,demo=demo,source=source_ref,limits=LIMITS,cases=cases,pose_command=command,
          temporary_pose=io.pin(export),resources=resource_ref,
          matched_labels=[r['label'] for c in cases for r in c['cuts'] if r['matched']])),flush=True)


if __name__ == '__main__':
    main()
