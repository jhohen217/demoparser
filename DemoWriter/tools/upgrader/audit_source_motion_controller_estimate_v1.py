"""Evaluate continuous body reconstruction with declared recorded-motion estimates.

One native seed per case is an explicit calibration role. Later native outputs
never supply controller inputs. This numerical pilot is not a bone/seam gate.
"""
import argparse
import collections
import json
from pathlib import Path
import numpy as np
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .source_state_deltas_v1 import expand,verify
from .source_motion_estimate_v1 import estimate
from .ground_body_values_2000947_v1 import update,compass
from .audit_live_server_ground_2000947_v2 import state
from .body_orientation_values_2000947_v1 import angle_difference


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('catalog','out'):p.add_argument('--'+name,type=Path,required=True)
    for name in('friction','stop-speed','intent-deadzone','maximum'):p.add_argument('--'+name,type=float,required=True)
    a=p.parse_args(argv);sr,s=document(a.catalog);cr,c=document(Path(s['control']['path']))
    io.require(cr==s['control']and s['section']=='live_server_ground'and not s['native_values_used'],'Exact source-only ground motion catalog required')
    clocks=[(r['label'],r['server_tick'])for r in s['clock']];verify(s['records'],clocks,s['source_digest'],s['samples'])
    recorded={tick:v for _,tick,v in expand(s['records'],clocks)};live=c['live_server_ground'];rows=[];windows=[]
    # Fixed exploratory limits before running this comparison. These neither
    # replace nor modify the frozen native bone/seam qualification policy.
    policy=dict(body_yaw_p95_degrees=.25,body_yaw_max_degrees=1.,minimum_state_share=.90,minimum_intent_compass_share=.95)
    for window in live['windows']:
        observed=window['rows'];seed=observed[0];begin=seed['global_tick_candidate'];end=observed[-1]['global_tick_candidate']
        previous=state(seed);body=recorded[begin]['m_angRotation'][1];targets={r['global_tick_candidate']:r for r in observed};case=[]
        for tick in range(begin+1,end+1):
            io.require(all(t in recorded for t in range(tick-2,tick+3)),'Complete exact five-packet stencil required')
            source=recorded[tick];motion=estimate([recorded[t]for t in range(tick-2,tick+3)],body_yaw=body,
                friction=a.friction,stop_speed=a.stop_speed,intent_deadzone=a.intent_deadzone)
            prediction=update(previous,scene_body_yaw=body,aim_yaw=source['m_angEyeAngles'][1],horizontal_speed=motion['horizontal_speed'],
                maxspeed=a.maximum,body_tick=tick,weapon_gameplay_state=50,intent=motion['intent'],velocity_direction=motion['velocity_direction'],duck_amount=source['m_flDuckAmount'])
            previous=prediction['state'];body=prediction['body_yaw']
            if tick not in targets:continue
            target=targets[tick];raw=bytes.fromhex(target['state_hex'])
            io.require(target['stationary_weapon_input']['gameplay_state']==50 and raw[0xbc]==0,'Only declared idle-weapon/nonfiltered native domain admitted')
            error=abs(angle_difference(body,target['values']['body_yaw']))
            point=dict(case=window['case'],tick=tick,predicted_body_yaw=body,observed_body_yaw=target['values']['body_yaw'],body_yaw_error=error,
                speed_error=motion['horizontal_speed']-target['values']['horizontal_speed'],
                predicted_state=previous['ground_state'],observed_state=target['ground_state'],state_exact=previous['ground_state']==target['ground_state'],
                predicted_intent_compass=compass(motion['intent']),observed_intent_compass=raw[0x59],intent_exact=compass(motion['intent'])==raw[0x59],
                intent_uncertain_or_zero=motion['intent_uncertain_or_zero'],trace=prediction['trace'])
            rows.append(point);case.append(point)
        errors=[r['body_yaw_error']for r in case];state_share=sum(r['state_exact']for r in case)/len(case);intent_share=sum(r['intent_exact']for r in case)/len(case)
        summary=dict(case=window['case'],compared=len(case),body_yaw_p95=float(np.quantile(errors,.95)),body_yaw_max=max(errors),
            state_share=state_share,intent_compass_share=intent_share,speed_error_p95=float(np.quantile([abs(r['speed_error'])for r in case],.95)),
            state_confusion=dict(collections.Counter(f"{r['observed_state']}->{r['predicted_state']}"for r in case)))
        summary['passed']=summary['body_yaw_p95']<=policy['body_yaw_p95_degrees']and summary['body_yaw_max']<=policy['body_yaw_max_degrees']and state_share>=policy['minimum_state_share']and intent_share>=policy['minimum_intent_compass_share'];windows.append(summary)
    io.require(io.pin(a.catalog)==sr and io.pin(s['control']['path'])==cr,'Source/target evidence changed')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase estimator report required')
    report=dict(schema='source-motion-controller-estimate-audit.v1',producer=io.pin(__file__),policy_source=io.pin(Path(estimate.__code__.co_filename)),
        controller=io.pin(Path(update.__code__.co_filename)),source_catalog=sr,control=cr,parameters=dict(friction=a.friction,stop_speed=a.stop_speed,intent_deadzone=a.intent_deadzone,maximum=a.maximum),
        fixed_exploratory_policy=policy,windows=windows,rows=rows,passed=all(w['passed']for w in windows),
        native_seed_role='Only first complete private controller state per case; source body angle seeds its orientation. No later native output supplies an input.',
        limitations=['Friction/stop-speed values are explicit supplied hypotheses,not recorded convar proof.','Weapon state50/maximum are declared controlled-domain inputs.','No deceleration filter,air/landing,collision or teleport qualification.','This is a numerical exploration,not a native-bone or seam pass.'],
        recorded_usercmd_recovered=False,candidate_changed=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as stream:json.dump(report,stream,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),windows=windows,passed=report['passed'])))
    return 0 if report['passed']else 2


if __name__=='__main__':raise SystemExit(main())
