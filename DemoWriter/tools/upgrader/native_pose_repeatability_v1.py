"""Measure same-input cached-pose repeatability, separate from pose accuracy.

Camera2 uses actual HUD arms/weapon; camera3 uses body/world weapon. All other
cached roles remain in the diagnostics, including potentially undrawn HUD data.
The fixed0.05-unit/0.25-degree diagnostic ceilings precede these experiments.
No repeatability pass alone qualifies original poses, seams or renderer output.
"""
import argparse
import json
import math
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .readonly_pose_metrics_v1 import conjugate,unit,rotate,multiply,angle

POSITION_LIMIT=.05
ANGLE_LIMIT=.25
REQUIRED_ROLES={2:('hud_arms','hud_weapon'),3:('pawn','weapon')}


def normalized(pose,pawn):
    root=pawn['records'][0];inverse=conjugate(unit(root[4:8]))
    return [(rotate(inverse,[row[i]-root[i]for i in range(3)]),multiply(inverse,unit(row[4:8])))for row in pose['records']]


def pose_errors(left,right,pawn_left,pawn_right):
    io.require(all(left[k]==right[k]for k in('model_name','names','parents','bone_order_sha256','bone_count')),
               'Repeat pose rig/model identity differs')
    io.require(len(left['records'])==len(right['records'])==left['bone_count']and left['bone_count']>0,
               'Complete repeat pose records required')
    io.require(all(len(r)==8 and all(math.isfinite(v)for v in r)for pose in(left,right,pawn_left,pawn_right)for r in pose['records']),
               'Finite native pose records required')
    p,q=normalized(left,pawn_left),normalized(right,pawn_right)
    own_p,own_q=normalized(left,left),normalized(right,right)
    return dict(bones=len(p),position=max(math.dist(a[0],b[0])for a,b in zip(p,q)),
        angle=max(angle(a[1],b[1])for a,b in zip(p,q)),root_position=math.dist(p[0][0],q[0][0]),root_angle=angle(p[0][1],q[0][1]),
        own_root_position=max(math.dist(a[0],b[0])for a,b in zip(own_p,own_q)),
        own_root_angle=max(angle(a[1],b[1])for a,b in zip(own_p,own_q)))


def samples(report):
    io.require(report['state']=='observations_collected'and not report['failures']and report['owned_process_closed']and
               report['process_exit_code']==0 and all(report[k]for k in('source_unchanged','runtime_unchanged','alias_removed')),
               'Closed unchanged successful repeat observation required')
    if report.get('observer_preroll_source'):
        io.require(report.get('observer_preroll_source_unchanged')is True,'Unchanged preroll producer required')
    if report.get('fixed_frame_time')is not None:
        io.require(report.get('frame_time_controls_restored')is True and report.get('frame_time_source_unchanged')is True,
                   'Unchanged and restored owned frame-time control required')
    if report.get('fps_limit')is not None:
        io.require(report.get('fps_limit_controls_restored')is True and report.get('fps_limit_source_unchanged')is True,
                   'Unchanged and restored owned FPS limit required')
    if report.get('shutdown_control_source'):
        io.require(report.get('shutdown_control_source_unchanged')is True,'Unchanged owned shutdown control required')
    io.require(not report.get('owned_shutdown',{}).get('forced_termination',False),
               'Natural owned client shutdown required')
    result={}
    for s in report['samples']:
        io.require(not s['errors']and not s.get('scene_errors')and len(s['actors'])==1 and
                   s['console_label_stable']and s['actual_paused_console_label']==s['requested_tick']and
                   s['observer_target_bracketed'],'Exact single-actor/camera sample required')
        a=s['actors'][0];mode=s['requested_observer_mode']
        for witness in(s['observer_target'],s['observer_target_after']):
            io.require(witness['mode']==mode and witness['target_wire_handle']==a['source_wire_handle']and
                       witness['target_full_handle']==a['pawn_full_handle'],'Repeat observer target or camera differs')
        io.require(a['two_pass_equal']and a['native_weapon_state']['two_pass_equal']and
                   a['native_weapon_identity']['two_pass_equal']and s['hud_pose_links']['two_pass_equal']and
                   s['owner_inventory_two_pass_equal']and not s.get('owned_model_inventory_error'),
                   'Paired native pose/state/identity/HUD reads required')
        io.require(a['native_weapon_identity']['weapon_full_handle']==a['active_weapon_full_handle']and
                   a['native_weapon_state']['weapon_full_handle']==a['active_weapon_full_handle'],
                   'Repeat active native weapon generation differs')
        key=(a['index'],a['source_wire_handle'],s['requested_tick'],mode)
        io.require(key not in result,'Unique repeat sample required');result[key]=(s,a)
    io.require(result,'Repeat samples required');return result


def compare(left,right):
    io.require(all(left[k]==right[k]for k in('demo','producer','reader','runtime','fast_mode','exact_seek',
        'requested_observer_modes','paused_settle_seconds','seek_timescale'))and
        left.get('observer_preroll_ticks',0)==right.get('observer_preroll_ticks',0)and
        left.get('observer_preroll_source')==right.get('observer_preroll_source')and
        left.get('fixed_frame_time')==right.get('fixed_frame_time')and
        left.get('fps_limit')==right.get('fps_limit')and
        left.get('fps_limit_control_source')==right.get('fps_limit_control_source')and
        left.get('shutdown_control_source')==right.get('shutdown_control_source')and
        left.get('frame_time_control_source')==right.get('frame_time_control_source'),
        'Same candidate, capture/reader, runtime, cameras and observation settings required')
    a,b=samples(left),samples(right);io.require(set(a)==set(b),'Same complete repeat schedule required')
    rows=[]
    for key,(s,x)in a.items():
        t,y=b[key]
        io.require(x['active_weapon_wire_handle']==y['active_weapon_wire_handle']and x['health']==y['health']and
                   x['native_weapon_state']['values']==y['native_weapon_state']['values']and
                   x['native_weapon_identity']['values']==y['native_weapon_identity']['values'],
                   'Repeat source weapon identity or active state differs')
        poses={role:(x[role],y[role])for role in('pawn','weapon')}
        poses.update({role:(s['hud_pose_links']['poses'][role],t['hud_pose_links']['poses'][role])for role in('hud_arms','hud_weapon')})
        for role,(p,q)in poses.items():
            errors=pose_errors(p,q,x['pawn'],y['pawn']);required=role in REQUIRED_ROLES[key[3]]
            rows.append(dict(pawn=key[0],tick=key[2],mode=key[3],role=role,required_for_camera=required,**errors,
                within_limits=errors['position']<=POSITION_LIMIT and errors['angle']<=ANGLE_LIMIT,
                left_clock=x['raw_clock'],right_clock=y['raw_clock']))
    required=[r for r in rows if r['required_for_camera']]
    return dict(samples=len(a),rows=rows,limits=dict(position_units=POSITION_LIMIT,angle_degrees=ANGLE_LIMIT),
        required_roles={str(k):list(v)for k,v in REQUIRED_ROLES.items()},
        required_exceedances=[r for r in required if not r['within_limits']],
        repeatable_within_limits=all(r['within_limits']for r in required),
        maximum_required_position=max(r['position']for r in required),maximum_required_angle=max(r['angle']for r in required),
        maximum_world_weapon_angle=max(r['angle']for r in rows if r['role']=='weapon'),
        native_pose_qualified=False,renderer_qualified=False,conversion_qualified=False,promoted=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('left','right','out'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--require-repeatable',action='store_true');args=parser.parse_args(argv)
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase repeatability report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    lr,left=document(args.left);rr,right=document(args.right)
    io.require(pin_demo(left['demo']['path'])==left['demo'],'Repeat demo changed')
    result=compare(left,right)
    result.update(schema='same-input-native-cached-pose-repeatability.v1',producer=io.pin(__file__),left=lr,right=rr,
        historical_limit_basis=io.pin(io.ROOT/'DemoWriter/reports/current-native-pose-2000943-20261116/AWP_STATE_CAUSALITY.json'),
        limitations='Repeatability only; exact phase, original pose accuracy, continuous action/seams and actual renderer submission remain unqualified. All measured roles retained; camera-specific required roles fixed in source before broader capture.')
    io.require(io.pin(args.left)==lr and io.pin(args.right)==rr,'Repeat inputs changed')
    args.out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:result[k]for k in('samples','repeatable_within_limits','maximum_required_position','maximum_required_angle','maximum_world_weapon_angle')}))
    return 1 if args.require_repeatable and not result['repeatable_within_limits']else 0


if __name__=='__main__':raise SystemExit(main())
