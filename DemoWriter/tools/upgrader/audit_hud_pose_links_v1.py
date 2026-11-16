"""Compare cached hand-to-weapon transforms to genuine playback, without frames."""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .readonly_pose_metrics_v1 import angle,conjugate,multiply,rotate,unit


def hand_transforms(arms,weapon):
    root=weapon['records'][0];inverse=conjugate(unit(root[4:8]));result={}
    for name in ('hand_L','hand_R'):
        io.require(name in arms['names'],'Named HUD hand missing')
        bone=arms['records'][arms['names'].index(name)]
        result[name]=dict(position=rotate(inverse,[bone[i]-root[i] for i in range(3)]),
                          rotation=multiply(inverse,unit(bone[4:8])),root_distance=math.dist(root[:3],bone[:3]))
    return result


def rows(path,require_genuine=False):
    ref,report=io.document(path)
    io.require(not require_genuine or report['schema']=='owned-readonly-genuine-control-playback.2000943.v1',
               'Reference must come from genuine current-build control playback')
    io.require(report['state']=='observations_collected' and not report['failures'] and
               report['owned_process_closed'] and report['source_unchanged'] and report['runtime_unchanged'] and
               report['alias_removed'] and report['paired_owner_inventory'] and report['hud_pose_links'],
               'Closed successful HUD observation required')
    for sample in report['samples']:
        value=sample['hud_pose_links'];poses=value['poses'];mode=sample['requested_observer_mode']
        io.require(sample['console_label_stable'] and sample['observer_target_bracketed'] and
                   sample['owner_inventory_two_pass_equal'] and value['two_pass_equal'] and
                   len(sample['actors'])==1 and not sample['errors'],'Bracketed exact HUD witness required')
        io.require(sample['actual_paused_console_label']==sample['requested_tick'] and
                   sample['observer_target']['mode']==mode==sample['observer_target_after']['mode'] and
                   sample['observer_target']['target_full_handle']==sample['actors'][0]['pawn_full_handle']==
                   sample['observer_target_after']['target_full_handle'],'Exact label and followed pawn required')
        io.require(all(value['before_clock'][k]==value['after_clock'][k] for k in
                       ('pointer','frame_candidate','tick_candidate')),'Paired HUD frame differs')
        io.require(poses['hud_weapon']['model_name']==poses['weapon']['model_name'],'HUD active resource differs')
        yield dict(observation=ref,demo=report['demo'],label=sample['actual_paused_console_label'],mode=mode,
                   pawn=sample['actors'][0]['index'],weapon_model=poses['hud_weapon']['model_name'],
                   arm_model=poses['hud_arms']['model_name'],hud_candidates=value['hud_weapon_candidates'],
                   hands=hand_transforms(poses['hud_arms'],poses['hud_weapon']),
                   server_hands=hand_transforms(poses['pawn'],poses['weapon']),
                   same_arm_array=value['pawn_to_hud_arms']['same_array'],
                   same_weapon_array=value['server_weapon_to_hud_weapon']['same_array'])


def compare(reference,candidate):
    result=[]
    for row in candidate:
        matches=[r for r in reference if all(r[k]==row[k] for k in ('mode','weapon_model','arm_model'))]
        io.require(matches,'No genuine reference with matching camera and arm/weapon resources')
        choices=[]
        for ref in matches:
            errors={}
            for role in ('hands','server_hands'):
                errors[role]={name:dict(position_error=math.dist(row[role][name]['position'],ref[role][name]['position']),
                    angle_error_degrees=angle(row[role][name]['rotation'],ref[role][name]['rotation'])) for name in row[role]}
            choices.append(dict(reference_label=ref['label'],errors=errors))
        best=min(choices,key=lambda c:max(e['position_error'] for e in c['errors']['hands'].values()))
        result.append(dict(**row,reference_comparisons=choices,nearest_hud_reference=best))
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--reference',type=Path,nargs='+',required=True)
    p.add_argument('--candidate',type=Path,nargs='+',required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    io.require(not a.out.exists(),'Fresh audit report required')
    reference=[r for path in a.reference for r in rows(path,require_genuine=True)]
    candidate=[r for path in a.candidate for r in rows(path)]
    result=compare(reference,candidate)
    by_mode={}
    for mode in sorted({r['mode'] for r in result}):
        errors=[e for r in result if r['mode']==mode for e in r['nearest_hud_reference']['errors']['hands'].values()]
        by_mode[str(mode)]=dict(samples=sum(r['mode']==mode for r in result),
            max_position_error=max(e['position_error'] for e in errors),
            max_angle_error_degrees=max(e['angle_error_degrees'] for e in errors))
    report=dict(schema='cached-hud-hand-to-weapon-comparison.v1',producer=io.pin(__file__),references=reference,rows=result,
        by_observer_mode=by_mode,
        max_nearest_hud_hand_position_error=max(e['position_error'] for r in result for e in r['nearest_hud_reference']['errors']['hands'].values()),
        max_nearest_hud_hand_angle_error_degrees=max(e['angle_error_degrees'] for r in result for e in r['nearest_hud_reference']['errors']['hands'].values()),
        scope='Selected paused poses and named hand-to-weapon transforms only; diagnostic comparisons, no fitted acceptance threshold.',
        limitations=['HUD bone buffers are distinct from server buffers; inactive cached models can remain attached.',
                     'Paired stable reads do not prove that the renderer refreshed or used the cached bones in the observed camera.',
                     'No draw-submission, visibility, HUD icon, lighting, animation-phase or full conversion pass.'],
        frames_saved=0,conversion_qualified=False,promoted=False)
    a.out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:v for k,v in report.items() if k.startswith('max_')},indent=2))


if __name__=='__main__':main()
