"""Compare recorded jump/view intents without asserting cross-build semantics.

Every one of18 input trials is retained. Old and current packet yaw are facts;
neither root-local poses nor a permissible conversion transform follow from
them. Actual native sampler phases remain separate evidence.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_remaining_source_support_v1 import signed_delta
from .audit_body_catchup_source_pilot_v1 import packet_pairs


def summarize(window, summary):
    rows=window['rows'];by_label={r['tick']:r for r in rows}
    takeoff,landing=summary['transitions']
    io.require([takeoff['kind'],landing['kind']]==['takeoff','landing'],'One source takeoff/landing required')
    before=by_label[takeoff['tick']-1];landed=by_label[landing['tick']]
    pairs=packet_pairs(rows,2.8)
    early=[p for p in pairs if -8<=p['server_pair'][1]-landing['server_tick']<=7]
    held=[p for p in early if p['eye_held_exactly']]
    return dict(case=window['case'],repeat=window['repeat'],takeoff=takeoff,landing=landing,
                airborne_source_ticks=landing['server_tick']-takeoff['server_tick'],
                prejump_step=before['source_kinematics']['planar_step_per_server_tick'],
                prejump_eye=before['source_motion']['m_angEyeAngles'],landing_eye=landed['source_motion']['m_angEyeAngles'],
                airborne_recorded_eye_reversal_degrees=signed_delta(before['source_motion']['m_angEyeAngles'][1],landed['source_motion']['m_angEyeAngles'][1]),
                early_pairs=early,early_held_eye_pairs=len(held),
                early_maximum_eye_body_separation=max(abs(p['body_minus_eye_yaw'])for p in early),
                early_maximum_held_eye_body_step=max((abs(p['body_yaw_step_per_server_tick'])for p in held),default=None),
                early_held_eye_body_steps_over_2_8=sum(p['quiet_eye_fast_body']for p in early),
                all_packet_maximum_eye_body_separation=summary['maximum_body_eye_separation'],
                all_packet_held_eye_body_steps_over_2_8=summary['quiet_eye_fast_body_pairs'])


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('outcome','trajectory','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);orr,outcome=document(args.outcome);tr,trajectory=document(args.trajectory)
    mr,motion=document(outcome['motion']['path']);pr,policy=io.document(outcome['policy']['path']);cr,control=document(outcome['control']['path'])
    io.require(mr==outcome['motion']and tr==policy['original_source_trajectory']and cr==outcome['control']
               and outcome['source']==motion['source']==control['recorded_demo']and outcome['every_window_jumped_and_landed']
               and control['owned_process_closed']and control['process_exit_code']==0 and control['planned_weapon_control']['settings_restored'],
               'Complete declared source acquisition and untouched original trajectory required')
    io.require(len(outcome['windows'])==len(motion['windows'])==18,'All18 trials required')
    windows=[]
    for window,summary in zip(motion['windows'],outcome['windows'],strict=True):
        io.require((window['case'],window['repeat'])==(summary['case'],summary['repeat']),'Original case/repeat order required')
        windows.append(summarize(window,summary))
    original=[];by_label={r['label']:r for r in trajectory['rows']}
    for label in range(425,441):
        a,b=by_label[label-1],by_label[label];elapsed=b['server_tick']-a['server_tick']
        eye=signed_delta(a['fields']['m_angEyeAngles'][1],b['fields']['m_angEyeAngles'][1])/elapsed
        body=signed_delta(a['fields']['m_angRotation'][1],b['fields']['m_angRotation'][1])/elapsed
        original.append(dict(pair=[label-1,label],server_pair=[a['server_tick'],b['server_tick']],elapsed_source_ticks=elapsed,
                             eye=a['fields']['m_angEyeAngles'],next_eye=b['fields']['m_angEyeAngles'],
                             body=a['fields']['m_angRotation'],next_body=b['fields']['m_angRotation'],
                             eye_yaw_step_per_server_tick=eye,body_yaw_step_per_server_tick=body,
                             eye_held_exactly=a['fields']['m_angEyeAngles']==b['fields']['m_angEyeAngles'],
                             body_minus_eye_yaw=signed_delta(b['fields']['m_angEyeAngles'][1],b['fields']['m_angRotation'][1])))
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase intent comparison required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    for ref in(orr,tr,mr,pr,cr):io.require(io.pin(ref['path'])==ref,'Intent comparison source changed')
    result=dict(schema='airturn-source-response.2000947.v1',producer=io.pin(__file__),outcome=orr,trajectory=tr,motion=mr,policy=pr,control=cr,
                original_landing_label=433,original_early_pairs=original,windows=windows,all18trials_retained=True,
                held_eye_fast_body_source_pairs=sum(w['all_packet_held_eye_body_steps_over_2_8']for w in windows),
                source_packet_clocks_are_not_native_sampler_phases=True,
                cross_build_orientation_convention_proved=False,normalization_or_body_rewrite_justified=False,
                source_graph_generation_time_qualified=False,calibration_admission=False,candidate_changed=False,thresholds_changed=False,
                conversion_qualified=False,promoted=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),trials=18,held_eye_fast_body_source_pairs=result['held_eye_fast_body_source_pairs'],
                         max_early_separation=max(w['early_maximum_eye_body_separation']for w in windows),
                         flight_ticks=sorted({w['airborne_source_ticks']for w in windows}))))


if __name__=='__main__':main()
