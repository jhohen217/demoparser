"""Explain a sealed seam result without changing its classifications or limits.

Recompute all physical boundary metrics and retain every focus pair. Geometry
and cached-root comparisons are diagnostics, never conditioning inputs or an
alternative pass. A failed envelope remains failed.
"""
import argparse
import json
import math
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v10 import load_audit
from .numeric_report_io_v3 import document
from .readonly_pose_metrics_v1 import relative_records,angle,rotate,conjugate,unit,JOINTS


def records(raw):
    return list(struct.iter_unpack('<8f',bytes.fromhex(raw)))


def recompute(before,after):
    ah=before['graph_fields']['_observed_body_pose_history']
    bh=after['graph_fields']['_observed_body_pose_history']
    names=ah['physical_rig_metadata']['names']
    io.require(ah['physical_rig_metadata']==bh['physical_rig_metadata'],'One identical physical rig required')
    a,b=records(ah['physical_transforms_hex']),records(bh['physical_transforms_hex'])
    ar,br=relative_records(dict(records=a)),relative_records(dict(records=b))
    distances=[math.dist(x[0],y[0])for x,y in zip(ar,br)]
    angles=[angle(x[1],y[1])for x,y in zip(ar,br)]
    joints=[i for i,name in enumerate(names)if name in JOINTS]
    all_at=max(range(len(names)),key=distances.__getitem__)
    joint_at=max(joints,key=distances.__getitem__)
    actual=dict(root_relative_max_bone_step=distances[all_at],root_relative_max_bone=names[all_at],
        root_relative_max_angle_degrees=max(angles),root_relative_max_joint_step=distances[joint_at],
        root_relative_max_joint=names[joint_at],root_relative_max_joint_angle_degrees=max(angles[i]for i in joints))
    io.require(all(after['label_boundary'][key]==value for key,value in actual.items()),
               'Every original physical boundary metric must reproduce exactly')
    ac,bc=records(ah['cached_output']['transforms_hex']),records(bh['cached_output']['transforms_hex'])
    predicted=[]
    for pose,h in ((a,ah),(b,bh)):
        target=h['procedural_eye']['geometry']['expected_world_target']
        predicted.append(rotate(conjugate(unit(pose[0][4:])),[target[i]-pose[0][i]for i in range(3)]))
    eye_at=names.index('eye_target')
    return dict(raw_metrics_reproduced=True,metric_maximum_bones=dict(all=names[all_at],joint=names[joint_at]),
        physical_root_rotation_step_degrees=angle(a[0][4:],b[0][4:]),
        cached_root_rotation_step_degrees=angle(ac[0][4:],bc[0][4:]),
        cached_root_position_step=math.dist(ac[0][:3],bc[0][:3]),
        actual_eye_target_relative_step=distances[eye_at],
        native_source_geometry_eye_target_relative_step=math.dist(*predicted),
        eye_geometry_position_errors=[h['procedural_eye']['geometry']['position_error']for h in (ah,bh)],
        retained_held_handles=[r['active_weapon_wire_handle']for r in (before,after)],
        retained_recipe_sha256=[r['graph_fields']['_observed_recipe_wire']['sha256']for r in (before,after)])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('comparison','calibration','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);rr,result=document(a.comparison);cr,calibration=io.document(a.calibration)
    io.require(result['calibration']==cr and result['design']==calibration['design'],'Exact sealed comparison and calibration required')
    _,design=io.document(result['design']['path'])
    _,audit,native=load_audit(result['audit']['path'],result['phase_audit']['path'])
    io.require(audit['source_phase_proof']==result['phase_audit'],
               'Exact canonical source/phase observation required')
    first={}
    for w in native['running_windows']:
        for row in w['rows']:first.setdefault(row['demo_label'],row)
    _,phase=document(result['phase_audit']['path']);sampled={}
    io.require(phase['observation']==audit['observation'],'Exact canonical native observation required')
    for row in phase['rows']:sampled.setdefault(row['label'],row)
    spans=design['independent_control']['focus_spans']if result['mode']=='independent-control'else[design['candidate_capture']['focus_labels']]
    details=[]
    for row in result['rows']:
        if not any(lo<=row['demo_label']<=hi for lo,hi in spans):continue
        lo,hi=row['previous_demo_label'],row['demo_label']
        witness=recompute(first[lo],first[hi]);settings=calibration['groups'].get(row['group'])
        violations=[]
        if settings and settings['covered']:
            for name,rule in settings['metric_limits'].items():
                value=row['observer_time']['observer_time_metrics'][name]
                if value>rule['limit']:
                    violations.append(dict(metric=name,actual=value,limit=rule['limit'],ratio=value/rule['limit'],
                                           sealed_maximum_witness=rule['maximum_witness']))
        details.append(dict(pair=[lo,hi],classification=row['classification'],group=row['group'],
            violations=violations,physical=witness,source_sampled_aim=row.get('source_sampled_relative_aim_step'),
            body_samplers=[sampled[t]['body_sampler']for t in (lo,hi)],
            source_scene_angles=[sampled[t]['body_sampled_source_angles']for t in (lo,hi)],
            source_eye_angles=[sampled[t]['eye_sampled_source_angles']for t in (lo,hi)]))
    io.require(len(details)==result['focus_gate']['expected_pairs'],'Every declared focus pair required')
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase failure diagnosis required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    output=dict(schema='sealed-source-sampled-seam-diagnosis.v1',producer=io.pin(__file__),comparison=rr,calibration=cr,
        focus_gate=result['focus_gate'],all_focus_physical_metrics_cold_recomputed=True,focus_pairs=details,
        classified_failures=[d for d in details if d['classification']!='within_observer_time_envelope'],
        diagnostic_bone_inputs_used=True,group_conditioning_changed=False,thresholds_changed=False,
        original_classifications_changed=False,seam_gate_passed=result['focus_gate']['passed'],
        source_pose_accuracy_qualified=False,conversion_qualified=False,
        limitation='Source-consistent procedural geometry and exact cache interpolation do not prove that every underlying reconstructed pose/clip is correct, or override a failed seam envelope.')
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(output,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),focus_pairs=len(details),failures=[dict(pair=d['pair'],violations=d['violations'])for d in output['classified_failures']])))


if __name__=='__main__':main()
