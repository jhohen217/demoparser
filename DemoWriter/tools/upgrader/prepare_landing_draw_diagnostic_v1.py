"""Select two predeclared source-only landing controls, without pose outcomes."""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .demo_file_io_v1 import pin_demo


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('control','timeline','motion','ground','forecast','out-prefix'):
        p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv)
    cr,control=io.document(a.control);tr,timeline=io.document(a.timeline)
    mr,motion=document(a.motion);gr,ground=io.document(a.ground);fr,forecast=io.document(a.forecast)
    pr,plan=io.document(control['planned_weapon_control']['plan']['path'])
    source=control['recorded_demo']
    io.require(timeline['control']==cr and timeline['plan']==pr and forecast['timeline']==tr and
        forecast['motion']==mr and all(doc['source']==source for doc in (timeline,motion,ground,forecast))and
        pin_demo(source['path'])==source,'Exact complete current source/control proofs required')
    io.require(control['owned_process_closed']and control['process_exit_code']==0 and
        control['planned_weapon_control']['settings_restored']and plan['pose_selection']['source_only']and
        not plan['pose_selection']['native_pose_outputs_used'],'Closed source-only landing diagnostic required')
    points={p[0]:p for p in ground['points']};landings=[e for e in ground['events']if e['kind']=='observed_landing']
    rows=[]
    io.require(len(forecast['windows'])==len(motion['windows'])==15,'Complete declared source pool required')
    for window,actual in zip(forecast['windows'],motion['windows']):
        io.require((window['case'],window['repeat'])==(actual['case'],actual['repeat']),'Original source pool ordering required')
        start=window['start'];first_focus=start+5;last_focus=start+27
        landing=max((e for e in landings if e['label']<=first_focus),key=lambda e:e['label'],default=None)
        reasons=list(window['focus_source_exclusions'])
        if landing is None or not 0<=first_focus-landing['label']<=32:reasons.append(dict(reason='no_recent_observed_landing'))
        by_label={r['tick']:r for r in actual['rows']}
        for label in range(first_focus,last_focus+1):
            before,after=points[label-1],points[label]
            if not (before[2]&1 and after[2]&1):reasons.append(dict(label=label,reason='airborne_pair'))
            if before[4]!=after[4]or after[4]<=0 or before[5]!=0 or after[5]!=0:
                reasons.append(dict(label=label,reason='health_or_life_change'))
            for endpoint in (label-1,label):
                original=by_label[endpoint]
                io.require(original['source_motion']['m_fFlags']==points[endpoint][2]and
                    original['source_motion']['m_iHealth']==points[endpoint][4],'Independent source field readers must agree')
                if original['source_motion']['m_flDuckAmount']>.01:reasons.append(dict(label=label,reason='other_stance'))
                weapon=original['recorded_weapon']
                if weapon['class_name']!='CAK47'or weapon['gameplay_state']!=11:
                    reasons.append(dict(label=label,reason='other_weapon_action'))
        rows.append(dict(case=window['case'],repeat=window['repeat'],start=start,end=start+31,
            focus_span=[first_focus,last_focus],landing=landing,source_ineligibility=reasons))
    selected=[row for row in rows if not row['source_ineligibility']][:2]
    io.require(len(selected)==2,'Two complete predeclared source-eligible landing windows required')
    io.require(a.out_prefix.is_absolute()and a.out_prefix.is_relative_to(io.SCRATCH),'Dockcase diagnostic prefix required')
    io.ordinary_path(a.out_prefix.parent,(io.SCRATCH,))
    selection_path=Path(str(a.out_prefix)+'.selection.json');capture_plan_path=Path(str(a.out_prefix)+'.plan.json')
    io.require(not selection_path.exists()and not capture_plan_path.exists()and not a.out_prefix.exists(),'Fresh diagnostic artifacts required')
    selection=dict(schema='landing-draw-source-only-selection.v1',producer=io.pin(__file__),control=cr,
        input_plan=pr,timeline=tr,motion=mr,ground=gr,forecast=fr,source=source,pool_windows=rows,selected=selected,
        source_only=True,native_bones_used=False,calibration_changed=False,independent_gate_claimed=False,conversion_qualified=False)
    with selection_path.open('x',encoding='utf8',newline='')as f:json.dump(selection,f,indent=2);f.write('\n')
    old_ref,old=io.document(io.SCRATCH/'source-sampled-seam-validation-2000947-v2.independent-plan.json')
    capture_plan=dict(old,source=source,original_source=source,previous=old_ref,
        windows=[dict(start=w['start'],end=w['end'])for w in selected],source_selection=io.pin(selection_path),
        purpose='Genuine landing-and-draw coverage diagnostic. Compare against the unchanged flat calibration only to test its applicability; no calibration,independent207-pair gate or candidate pass is claimed.',
        candidate_run=False,source_previously_inspected=True,conversion_qualified=False)
    with capture_plan_path.open('x',encoding='utf8',newline='')as f:json.dump(capture_plan,f,indent=2);f.write('\n')
    print(json.dumps(dict(selection=io.pin(selection_path),plan=io.pin(capture_plan_path),starts=[w['start']for w in selected],source_landing_focus_ages=[w['focus_span'][0]-w['landing']['label']for w in selected])))


if __name__=='__main__':main()
