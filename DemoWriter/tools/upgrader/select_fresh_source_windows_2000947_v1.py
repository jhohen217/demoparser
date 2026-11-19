"""Select the first source-eligible repetitions before native pose validation.

All pool windows and reasons remain visible. No native bone, error, envelope
or training group coverage can select a held-out window.
"""
import argparse
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo


def choose(cases, windows, required):
    selected = []
    for case in cases:
        pool = [w for w in windows if w['case'] == case]
        io.require([w['repeat'] for w in pool] == list(range(len(pool))),
                   'Every original repetition in original order required')
        eligible = [w for w in pool if not w['source_ineligibility']]
        io.require(len(eligible) >= required, 'Insufficient source-eligible repetitions; do not shrink held-out scope')
        selected.extend(eligible[:required])
    return selected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('plan','forecast','motion','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    pr,plan = io.document(args.plan)
    fr,forecast = io.document(args.forecast)
    mr,motion = document(args.motion)
    policy = plan['independent_selection']
    io.require(policy == dict(pool_windows=15,required_windows=9,per_case_required=3,
        selection='first3source_eligible_in_original_repetition_order_per_case',source_only=True,
        native_bones_used_for_selection=False,focus_offsets=[5,27],required_pairs=207),
        'Exact predeclared full independent selection required')
    io.require(forecast['motion']==mr and forecast['source']==motion['source'] and
        forecast['source_counts_are_not_native_pair_counts'] and forecast['all_planned_windows_retained'] and
        len(forecast['windows'])==len(motion['windows'])==policy['pool_windows'],
        'Complete original source-only pool required')
    _,timeline = io.document(forecast['timeline']['path'])
    io.require(timeline['plan']==pr and timeline['source']==motion['source'] and
               pin_demo(motion['source']['path'])==motion['source'],'Original fresh source plan and DEM required')
    rules_ref,rules_design = io.document(forecast['eligibility_design']['path'])
    io.require(rules_ref==forecast['eligibility_design'],'Original source eligibility rules changed')
    rules = rules_design['eligibility']
    windows = []
    for expected,actual in zip(forecast['windows'],motion['windows']):
        io.require((expected['case'],expected['repeat'])==(actual['case'],actual['repeat']) and
                   expected['focus_offsets']==[5,27],'Every original source window and focus required')
        start=expected['start'];by_label={r['tick']:r for r in actual['rows']}
        reasons=list(expected['focus_source_exclusions'])
        for label in range(start+5,start+28):
            io.require(label in by_label and label-1 in by_label,'Every focused pair needs both source endpoints')
            a,b=by_label[label-1],by_label[label]
            am,bm=a['source_motion'],b['source_motion']
            if not (am['m_fFlags']&1 and bm['m_fFlags']&1):reasons.append(dict(label=label,reason='airborne'))
            if max(am['m_flDuckAmount'],bm['m_flDuckAmount'])>rules['standing_duck_maximum']:
                reasons.append(dict(label=label,reason='other_stance'))
            if bm['m_iHealth']<=0 or am['m_iHealth']!=bm['m_iHealth']:
                reasons.append(dict(label=label,reason='health_change'))
            if any(r['recorded_weapon']['class_name']!=rules['weapon_class'] or
                   r['recorded_weapon']['gameplay_state']!=11 for r in (a,b)):
                reasons.append(dict(label=label,reason='other_weapon_or_state'))
            if a['recorded_weapon']['active_wire_handle']!=b['recorded_weapon']['active_wire_handle']:
                reasons.append(dict(label=label,reason='weapon_switch'))
        windows.append(dict(case=expected['case'],repeat=expected['repeat'],start=start,end=start+31,
                            focus_span=[start+5,start+27],source_ineligibility=reasons))
    selected=choose([case['name']for case in plan['cases']],windows,policy['per_case_required'])
    io.require(len(selected)==policy['required_windows'] and sum(w['focus_span'][1]-w['focus_span'][0]+1
               for w in selected)==policy['required_pairs'],'Full nine-window/207-pair scope required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase source-only selection required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    result=dict(schema='fresh-independent-source-selection.2000947.v1',producer=io.pin(__file__),
        plan=pr,forecast=fr,motion=mr,source=motion['source'],pool_windows=windows,selected=selected,
        starts=[w['start']for w in selected],focus_spans=[w['focus_span']for w in selected],required_pairs=207,
        source_only=True,native_pose_outputs_used=False,thresholds_changed=False,conversion_qualified=False)
    io.require(all(io.pin(ref['path'])==ref for ref in (pr,fr,mr)),'Source-only selection inputs changed')
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),starts=result['starts'],required_pairs=207)))


if __name__=='__main__':
    main()
