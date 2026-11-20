"""Measure stock AK turn recipes and clocks against the source motion."""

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


LIMITS = dict(xy=25,z=1,eye=4,body=6,velocity_peak=28)
LABEL_OFFSETS = range(-2,4)


def stride_summary(response):
    clocks = []
    for row in response:
        gait = [s['phase'] for s in row['recipe']['samplers'] if Path(s['resource']).stem.startswith(('run_','walk_'))]
        if not gait or len(set(gait))!=1:
            return []
        clocks.append(gait[0])
    return [(b-a)%65536 for a,b in zip(clocks,clocks[1:])]


def assess(case,table,clock,source,handoff,context,mapping):
    output = dict(case=case['case'],refusal=case.get('refusal'),candidates=[])
    if output['refusal']:
        return output
    cut = handoff['tick']
    anchor = source[cut]['source_origin']
    points = {}
    for t in range(case['settled']['tick'],case['finish_clock']+1):
        row = table.get(clock.get(t))
        if row and row['life_state']=='0' and int(row['flags'] or 0)&1 and row['duck_amount']=='0.000' and \
                row['active_weapon_handle']==str(case['settled']['handle']):
            points[t] = position(row,anchor)
    velocity = {t:[64*(a-b) for a,b in zip(points[t][:2],points[t-1][:2])]
                for t in points if t-1 in points}
    ranked = []
    for t in range(case['turn']['tick']-3,case['turn']['tick']+14):
        if not all(t+i in velocity for i in LABEL_OFFSETS):
            continue
        errors = dict(xy=math.dist(points[t][:2],anchor[:2]),
                      z=max(abs(points[t+i][2]-source[cut+i]['source_origin'][2]) for i in LABEL_OFFSETS),
                      eye=max(angle_error(float(table[clock[t+i]]['eye_yaw']),source[cut+i]['source_eye'])
                              for i in LABEL_OFFSETS),
                      body=max(angle_error(float(table[clock[t+i]]['body_yaw']),source[cut+i]['source_body'])
                               for i in LABEL_OFFSETS),
                      velocity_peak=max(math.dist(velocity[t+i],source[cut+i]['position_velocity'][:2])
                                        for i in LABEL_OFFSETS))
        score = sum((v/LIMITS[k])**2 for k,v in errors.items())
        ranked.append((score,t,errors))
    for _,t,errors in sorted(ranked):
        failures = [name for name,v in errors.items() if v>LIMITS[name]]
        if failures and len(output['candidates'])>=3:
            continue
        response = [dict(label=clock[t+i],offset=i,position=points[t+i],velocity_xy=velocity[t+i],
                         recipe=recipe(table[clock[t+i]],context,mapping)) for i in LABEL_OFFSETS]
        left,right = ({Path(s['resource']).stem for s in response[j]['recipe']['samplers']} for j in (1,2))
        expected_left = handoff['outgoing']+'_rifle'
        expected_right = handoff['incoming']+'_rifle'
        same_handoff = expected_left in left-right and expected_right in right-left and 'run_n_rifle' in left&right
        output['candidates'].append(dict(label=clock[t],errors=errors,outside_limits=failures,
                                         same_handoff=same_handoff,strides=stride_summary(response),response=response))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--recording',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    record_ref,record = document(args.recording)
    trace_ref,trace = document(record['ak_turn_trace']['path'])
    demo = pin_demo(record['recorded_demo']['path'])
    io.require(record['owned_process_closed'] and record['state']=='observations_collected' and
               record['sources_unchanged'] and record['runtime_unchanged'] and record['recording_kind']=='sourcetv' and
               record['requested_weapons']==['ak47'] and record['process_exit_code']==record['frames_saved']==0 and
               record['process_memory_writes']==0 and not record['dll_injection'] and
               record['modules']['client.dll']['sha256']==CLIENT_SHA and demo==record['recorded_demo'] and
               trace_ref==record['ak_turn_trace'] and
               all(s['graph_fields']['m_nSerializePoseRecipeVersionAG2']==VERSION for s in record['samples']),
               'Exact closed stock AK turn recording required')
    data = Path(demo['path']).read_bytes()
    labels = {f[2] for f in wire.frames(data) if f[1]&~64 in (7,13) and f[2]>0}
    clock = packet_server_clock(data,labels)
    ref,resources = document(DEFAULT_PROFILE)
    mapping,tools = ResourceIndexMap(resources),Toolset()
    context = dict(mapping.context(VERSION),recipe_version=VERSION)
    args.out.mkdir()
    export = args.out/'temporary-pose.csv'
    command = [str(tools.tool('demo-writer')),'pose',demo['path'],'--entity',str(record['local_player']['pawn_index']),
               '--from','1','--to',str(max(labels)),'--output',str(export)]
    subprocess.run(command,check=True,capture_output=True,timeout=120)
    with export.open(newline='',encoding='utf8') as f:
        table = {int(r['tick']):r for r in csv.DictReader(f)}
    source = {row['source_tick']:row for row in trace['rows']}
    cases = [assess(case,table,clock,source,record['ak_turn_handoff'],context,mapping)
             for case in record['ak_turn_cases']]
    matched = [r['label'] for c in cases for r in c['candidates'] if not r['outside_limits'] and r['same_handoff']]
    io.require(io.pin(args.recording)==record_ref and io.pin(trace_ref['path'])==trace_ref and
               pin_demo(demo['path'])==demo and io.pin(DEFAULT_PROFILE)==ref,'Stock turn audit inputs changed')
    tools.check_unchanged()
    result = dict(schema='stock-ak-turn-study.2000948.v1',producer=io.pin(__file__),recording=record_ref,
                  demo=demo,source_trace=trace_ref,limits=LIMITS,resources=ref,temporary_export=io.pin(export),
                  pose_command=command,cases=cases,matched_labels=matched)
    print(dump(args.out/'result.json',result),flush=True)


if __name__=='__main__':
    main()
