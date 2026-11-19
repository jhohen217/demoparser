"""Compare typed packet orientation inputs and actual native root composition.

Raw punch bases are deliberately not substituted for evaluated recoil. This
diagnostic isolates missing inputs and coordinate facts; it does not fit a
clock, rewrite body angles, admit calibration, or claim an old-pose match.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import re
import struct
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .audit_running_pose_v1 import packet_server_clock
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire
from .audit_remaining_source_support_v1 import signed_delta
from .native_qangle_blend_2000947_v1 import quaternion
from .readonly_pose_metrics_v1 import angle


def primitive(raw):
    match=re.fullmatch(r'(F32|I32|U32|U64|VecXYZ)\((.*)\)',raw)
    io.require(match is not None,'Explicit numeric field primitive required')
    value=json.loads(match[2])
    values=value if isinstance(value,list)else[value]
    io.require(all(type(v)in(int,float)and math.isfinite(v)for v in values),'Finite numeric field required')
    if match[1]=='VecXYZ':io.require(len(values)==3,'Three angle components required')
    return value


def native_roots(native):
    result=[]
    for window in native['running_windows']:
        for row in window['rows']:
            h=row['graph_fields']['_observed_body_pose_history'];rig=h['physical_rig_metadata']
            io.require(rig['names'][0]=='root_motion'and rig['parents'][0]==-1 and h['two_pass_equal'],'Paired root-motion rig required')
            local=struct.unpack_from('<8f',bytes.fromhex(h['cached_output']['transforms_hex']))
            physical=struct.unpack_from('<8f',bytes.fromhex(h['physical_transforms_hex']))
            scene=h['scene_transform_history']['scene_absolute_rotation'];q=quaternion(scene)
            result.append(dict(label=row['demo_label'],client_frame=row['client_frame'],root_local=list(local),
                               physical_root_quaternion=list(physical[4:]),scene_angles=scene,
                               local_root_identity=local==(0.,0.,0.,1.,0.,0.,0.,1.),
                               physical_root_scene_angle_error=angle(physical[4:],q)))
    io.require(result,'Complete nonempty native cohort required');return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('trajectory','outcome','native-comparison','static-proof','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);tr,trajectory=document(args.trajectory);orr,outcome=document(args.outcome);nr,comparison=document(args.native_comparison);sr,static=io.document(args.static_proof)
    mr,motion=document(outcome['motion']['path']);cr,control=document(outcome['control']['path'])
    io.require(comparison['source_response']and comparison['all6windows_complete']and len(comparison['parents'])==3
               and outcome['source']==motion['source']==control['recorded_demo']and control['owned_process_closed']and control['process_exit_code']==0
               and static['complete_direct_update_dispatch_resolved']and not static['body_orientation_conversion_qualified'],
               'Exact complete current sources/native pilot and static body-yaw proof required')
    rr,response=document(comparison['source_response']['path']);io.require(rr==comparison['source_response']and response['outcome']==orr,'Same actual pilot required')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase orientation report required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,));tools=Toolset();temporary=[];definitions=[];roles=[];duplicates=[]
    old_labels=[r['label']for r in trajectory['rows']]
    current_labels=[]
    for window in outcome['windows']:
        landing,=[e for e in window['transitions']if e['kind']=='landing'];current_labels.extend(range(landing['tick']-8,landing['tick']+24))
    old=dict(role='original',source=trajectory['source'],pawn=trajectory['pawn'],serial=trajectory['pawn_wire_handle']>>14,cid=trajectory['class_id'],labels=old_labels,
             fields=dict(punch='m_aimPunchAngle',velocity='m_aimPunchAngleVel',base_tick='m_aimPunchTickBase',fraction='m_aimPunchTickFraction'))
    current=dict(role='current',source=outcome['source'],pawn=control['local_player']['pawn_index'],serial=control['local_player']['pawn_wire_handle']>>14,cid=45,labels=sorted(set(current_labels)),
                 fields=dict(punch='m_predictableBaseAngle',velocity='m_predictableBaseAngleVel',base_tick='m_predictableBaseTick',fraction='m_predictableBaseTickInterpAmount',
                             unpredictable_punch='m_unpredictableBaseAngle',unpredictable_tick='m_unpredictableBaseTick'))
    for spec in(old,current):
        spec['fields'].update(eye='m_angEyeAngles',body='m_angRotation',flags='m_fFlags',maxspeed='m_flMaxspeed')
        source=spec['source'];io.require(pin_demo(source['path'])==source,'Original source changed')
        data=Path(source['path']).read_bytes();checkpoints={f[2]for f in wire.frames(data)if f[1]&~64==13};clock={label:tick for tick,label in packet_server_clock(data,spec['labels']).items()}
        io.require(set(clock)==set(spec['labels']),'Every actual packet clock required')
        query_path=args.out.with_suffix('.'+spec['role']+'-query.json');io.require(not query_path.exists(),'Fresh temporary query required')
        def q(label,paths):return dict(tick=label,entity_id=spec['pawn'],serial=spec['serial'],class_id=spec['cid'],field_paths=paths)
        def fields(queries):
            definitions.append(dict(role=spec['role'],queries=queries))
            query_path.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
            raw=subprocess.check_output([str(tools.tool('audit-entity-fields')),source['path'],str(query_path)],timeout=120)
            io.require(len(raw)<16*1024**2,'Bounded typed source response required');rows,repeat=reconcile(json.loads(raw),checkpoints);duplicates.extend(repeat);return rows
        seed=fields([q(spec['labels'][0],[])]);paths={}
        for key,name in spec['fields'].items():
            matches=[r for r in seed if r['field_name'].rsplit('.',1)[-1]==name and (name!='m_angRotation'or'.CBodyComponent'in r['field_name'])]
            io.require(len(matches)==1,'Unique exact source field required: '+name);paths[key]=matches[0]['field_path']
        by_path={tuple(p):k for k,p in paths.items()};values=collections.defaultdict(dict)
        for offset in range(0,len(spec['labels']),128):
            labels=spec['labels'][offset:offset+128]
            for row in fields([q(label,list(paths.values()))for label in labels]):
                key=by_path.get(tuple(row['field_path']));io.require(key is not None and row['tick']in labels and key not in values[row['tick']]
                    and row['entity_id']==spec['pawn']and row['serial']==spec['serial']and row['class_id']==spec['cid'],'One exact lifetime/type field per packet required')
                values[row['tick']][key]=dict(raw=row['value'],value=primitive(row['value']),field_name=row['field_name'],schema_type=row['schema_type'])
        io.require(set(values)==set(spec['labels'])and all(set(v)==set(paths)for v in values.values()),'All selected source fields required')
        points=[]
        for label in spec['labels']:
            cells=values[label];v=lambda key:cells[key]['value'];eye,body,punch=v('eye'),v('body'),v('punch')
            hypothesis=(eye[1]+2*punch[1]+180)%360-180
            points.append(dict(label=label,server_tick=clock[label],fields=cells,grounded=bool(v('flags')&1),
                               raw_base_tick_minus_packet_tick=v('base_tick')-clock[label],
                               body_minus_eye_yaw=signed_delta(eye[1],body[1]),
                               raw_twice_base_plus_eye_yaw_hypothesis=hypothesis,
                               hypothesis_to_recorded_body_error_degrees=abs(signed_delta(hypothesis,body[1])),
                               raw_base_hypothesis_is_not_evaluated_recoil=True))
        roles.append(dict(role=spec['role'],source=source,pawn=spec['pawn'],serial=spec['serial'],class_id=spec['cid'],field_paths=paths,rows=points,
                          nonzero_punch_rows=sum(any(v!=0 for v in p['fields']['punch']['value'])for p in points),
                          nonzero_velocity_rows=sum(any(v!=0 for v in p['fields']['velocity']['value'])for p in points),
                          base_tick_minus_packet_tick_counts=dict(collections.Counter(p['raw_base_tick_minus_packet_tick']for p in points)),
                          maximum_raw_base_hypothesis_body_error=max(p['hypothesis_to_recorded_body_error_degrees']for p in points)))
        temporary.append(io.pin(query_path));io.require(pin_demo(source['path'])==source,'Read source changed')
    roots=[];parents=[]
    for parent in comparison['parents']:
        ref,native=document(parent['observation']['path']);io.require(ref==parent['observation']and native['owned_process_closed']and native['process_exit_code']==0
            and native['fps_limit_controls_restored']and native['demo_prediction_control_restored'],'Closed successful native parent required')
        rows=native_roots(native);roots.extend(dict(batch=parent['batch'],**row)for row in rows);parents.append(ref)
    tools.check_unchanged()
    for ref in(tr,orr,nr,sr,mr,cr,rr):io.require(io.pin(ref['path'])==ref,'Orientation diagnostic input changed')
    result=dict(schema='orientation-representation-diagnostic.2000947.v1',producer=io.pin(__file__),trajectory=tr,outcome=orr,native_comparison=nr,static_proof=sr,
                source_response=rr,motion=mr,control=cr,roles=roles,query_definitions=definitions,temporary_queries=temporary,identical_checkpoint_fields=duplicates,toolset=tools.receipt(),
                native_parents=parents,native_root_rows=roots,native_observations=len(roots),local_root_identity_rows=sum(r['local_root_identity']for r in roots),
                maximum_physical_root_scene_angle_error=max(r['physical_root_scene_angle_error']for r in roots),
                evaluated_recoil_or_legacy_mapping_qualified=False,raw_body_angle_replacement_qualified=False,
                body_pose_accuracy_qualified=False,candidate_changed=False,thresholds_changed=False,calibration_admission=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),native_observations=len(roots),identity_roots=result['local_root_identity_rows'],
                         maximum_root_scene_error=result['maximum_physical_root_scene_angle_error'],
                         roles=[{k:r[k]for k in('role','nonzero_punch_rows','nonzero_velocity_rows','maximum_raw_base_hypothesis_body_error')}for r in roles])))


if __name__=='__main__':main()
