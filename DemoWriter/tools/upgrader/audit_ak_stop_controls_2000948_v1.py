"""Compare stock AK stop trajectories and their published recipes to the source."""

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
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import wire
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


LIMITS = {
    'axis_stop': dict(x=1,y=16,z=1,eye_yaw=2,body_yaw=6,pre_error=24,post_error=20),
    'planted_stop': dict(x=10,y=16,z=1,eye_yaw=4,body_yaw=6,velocity_peak_error=36),
}


def detect(case,target,rows,clock,context,mapping):
    if case.get('refusal'):
        return dict(kind=case['kind'],case=case['case'],refusal=case['refusal'],cuts=[])
    settled, stop = case['settled'],case['finish_clock']
    root = target['root']
    usable = {}
    for tick in range(settled['tick'],stop+1):
        row = rows.get(clock.get(tick))
        if (row and row['life_state']=='0' and int(row['flags'] or 0)&1 and
                row['duck_amount']=='0.000' and row['active_weapon_handle']==str(settled['handle'])):
            usable[tick] = position(row,root)
    velocity = {t:[64*(b-a) for a,b in zip(usable[t-1][:2],p[:2])] for t,p in usable.items() if t-1 in usable}
    required = range(-5,6)
    source = {s['tick']-target['source_tick']:s for s in target['trajectory']}
    cuts = []
    axis = target['kind']=='axis_stop'
    for tick in sorted(velocity):
        if not all(tick+offset in velocity for offset in required):
            continue
        pre, post = velocity[tick-2],velocity[tick]
        if axis:
            if pre[0] <= 90 or max(abs(velocity[tick+i][0]) for i in range(3)) >= 2 or +                    abs(velocity[tick-1][0]) < 3 or post[1] > -110:
                continue
        elif math.hypot(*velocity[tick-1])<50 or math.hypot(*post)>=50 or +                math.hypot(*velocity[tick+3])>15:
            continue
        contact = rows[clock[tick]]
        errors = {k:abs(a-b) for k,a,b in zip(('x','y','z'),usable[tick],root)}
        errors.update(eye_yaw=angle_error(float(contact['eye_yaw']),source[0]['eye_yaw']),
                      body_yaw=angle_error(float(contact['body_yaw']),source[0]['body_yaw']))
        if axis:
            errors.update(pre_error=math.dist(pre,target['incoming']),post_error=math.dist(post,target['outgoing']))
        else:
            errors['velocity_peak_error'] = max(math.dist(velocity[tick+i],[64*x for x in source[i]['position_delta'][:2]])
                                                for i in range(-5,4))
        limits = LIMITS[target['kind']]
        failures = [k for k,v in errors.items() if v>limits[k]]
        response = [dict(offset=i,label=clock[tick+i],velocity_xy=velocity[tick+i],position=usable[tick+i],
                         eye_yaw=float(rows[clock[tick+i]]['eye_yaw']),body_yaw=float(rows[clock[tick+i]]['body_yaw']),
                         recipe=recipe(rows[clock[tick+i]],context,mapping)) for i in required]
        cuts.append(dict(label=clock[tick],server_tick=tick,errors=errors,outside_limits=failures,
                         matched=not failures,response=response))
    return dict(kind=case['kind'],case=case['case'],usable_labels=len(usable),
                xy_extent={axis:[min((p[i] for p in usable.values()),default=None),
                                 max((p[i] for p in usable.values()),default=None)] for i,axis in enumerate('xy')},
                cuts=cuts)


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--control',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    control_ref, control = document(args.control)
    demo = pin_demo(control['recorded_demo']['path'])
    motion = control['ak_stop_source']
    io.require(control['state']=='observations_collected' and control['owned_process_closed'] and
               control['runtime_unchanged'] and control['sources_unchanged'] and
               control['process_exit_code']==control['frames_saved']==0 and control['recording_kind']=='sourcetv' and
               control['modules']['client.dll']['sha256']==CLIENT_SHA and control['requested_weapons']==['ak47'] and
               demo==control['recorded_demo'] and io.pin(motion['path'])==motion and not control['dll_injection'] and
               control['process_memory_writes']==0,'Exact-build closed stock AK SourceTV recording required')
    data = Path(demo['path']).read_bytes()
    labels = {f[2] for f in wire.frames(data) if f[1]&~64 in (7,13) and f[2]>0}
    clock = packet_server_clock(data,labels)
    mapping_ref,resources = document(DEFAULT_PROFILE)
    mapping, tools = ResourceIndexMap(resources),Toolset()
    context = dict(mapping.context(VERSION),recipe_version=VERSION)
    io.require(control['samples'] and all(row['graph_fields']['m_nSerializePoseRecipeVersionAG2']==VERSION
                                          for row in control['samples']), 'Native recipe version witness required')
    args.out.mkdir()
    pose = args.out/'temporary-pose.csv'
    cmd = [str(tools.tool('demo-writer')),'pose',demo['path'],'--entity',str(control['local_player']['pawn_index']),
           '--from','1','--to',str(max(labels)),'--output',str(pose)]
    subprocess.run(cmd,check=True,capture_output=True,timeout=180)
    with pose.open(newline='',encoding='utf8') as stream:
        rows = {int(row['tick']):row for row in csv.DictReader(stream)}
    targets = {t['kind']:t for t in control['ak_stop_targets']}
    runway = control.get('axis_runway')
    if runway:
        prior = runway['recording']
        io.require(io.pin(prior['path']) == prior,'Stock axis runway evidence changed')
        targets['axis_stop'] = dict(targets['axis_stop'],root=runway['root'])
    cases = [detect(c,targets[c['kind']],rows,clock,context,mapping) for c in control['ak_stop_cases']]
    io.require(pin_demo(demo['path']) == demo and io.pin(args.control)==control_ref and
               io.pin(DEFAULT_PROFILE)==mapping_ref,'Stock selection input changed')
    tools.check_unchanged()
    result = dict(schema='stock-ak-stop-selection.2000948.v1',producer=io.pin(__file__),control=control_ref,
                  demo=demo,limits=LIMITS,temporary_pose=io.pin(pose),pose_command=cmd,mapping=mapping_ref,
                  axis_runway=runway,
                  cases=cases,matched_labels={k:[r['label'] for c in cases if c['kind']==k
                                                for r in c['cuts'] if r['matched']] for k in targets})
    print(dump(args.out/'result.json',result),flush=True)


if __name__ == '__main__':
    main()
