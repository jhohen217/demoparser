"""Check the diagnostic orientation records without admitting a seam producer.

The frozen seven-stage gate correctly rejects this new wrapper family. Its
failure remains; these explicit checks establish only the added read-only
state observations, closed ownership, labels and immutable source bindings.
"""
import argparse
import collections
import json
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('observation','plan','gate-attempt','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);nr,native=document(args.observation);pr,plan=io.document(args.plan);gr,gate=io.document(args.gate_attempt)
    root=Path(__file__).parent;capture=root/'current_capture_2000939';sr,static=io.document(io.SCRATCH/'body-yaw-updater-static-2000947-v1.json')
    io.require(native['reader']==io.pin(capture/'capture_body_orientation_inputs_2000947_v1.py')and
               native['state']=='observations_collected'and not native['failures']and native['owned_process_closed']and native['process_exit_code']==0
               and all(native[k]for k in ('source_unchanged','runtime_unchanged','alias_removed','fps_limit_controls_restored','demo_prediction_control_restored','adapter_sources_unchanged'))
               and all(io.pin(ref['path'])==ref for ref in native['adapter_sources']),'Exact closed restored read-only diagnostic required')
    io.require(native['demo']==plan['source']and [w['requested_tick']for w in native['running_windows']]==[w['start']for w in plan['windows']]
               and native['frames_saved']==0 and not native['dll_injection']and native['process_memory_writes']==native['engine_function_calls']==0,
               'Predeclared original source/selection and numeric-only scope required')
    io.require(gate['observation']==nr and gate['plan']==pr and gate['state']=='failed'and len(gate['stages'])==3
               and [stage['exit_code']for stage in gate['stages']]==[0,0,1]and 'Typed normal-step current collector required'in gate['error'],
               'Retain actual source/recipe/component results and frozen-wrapper refusal')
    rows=[];states=collections.Counter();initialized=0
    offsets=dict(previous_aim_yaw=0x30,previous_horizontal_speed=0x34,maxspeed_candidate=0xa0,horizontal_speed_candidate=0xa4,aim_yaw=0xc4,aim_pitch=0xc8,selected_body_yaw=0xd8)
    for window in native['running_windows']:
        start=window['requested_tick'];observed={r['demo_label']for r in window['rows']}
        io.require(set(range(start,start+32))<=observed and len(window['rows'])>=64,'All32labels and64observations required')
        for row in window['rows']:
            h=row['graph_fields']['_observed_body_pose_history'];state=h['movement_orientation_inputs'];raw=bytes.fromhex(state['state_hex'])
            io.require(state['profile']==sr and len(raw)==static['state_schema']['size']==0xe0 and state['state_address']==state['movement_component']+0x310
                       and h['two_pass_equal']and state['values']=={name:struct.unpack_from('<f',raw,at)[0]for name,at in offsets.items()}
                       and state['state_pawn_pointer']==struct.unpack_from('<Q',raw,0x48)[0]
                       and state['state_pawn_initialized']==bool(state['state_pawn_pointer'])
                       and state['flag58']==raw[0x58]and state['ground_state']==raw[0x19],
                       'Every paired exact typed state record must cold-decode')
            initialized+=state['state_pawn_initialized'];states[state['state_hex']]+=1
            rows.append(dict(label=row['demo_label'],client_frame=row['client_frame'],**state))
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase diagnostic audit required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='native-orientation-input-diagnostic-audit.2000947.v1',producer=io.pin(__file__),observation=nr,plan=pr,frozen_gate_attempt=gr,static_proof=sr,
                rows=rows,unique_state_raw_counts=dict(states),observations=len(rows),initialized_pawn_state_rows=initialized,
                every32label_and64samples_per_window=True,all_added_state_records_cold_decoded=True,
                unused_state_observed_in_demo_playback=initialized==0,server_animation_state_inputs_qualified=False,
                admitted_complete_seam_capture=False,frozen_seven_stage_gate_passed=False,
                candidate_changed=False,thresholds_changed=False,calibration_admission=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),observations=len(rows),initialized=initialized,unique_states=len(states))))


if __name__=='__main__':main()
