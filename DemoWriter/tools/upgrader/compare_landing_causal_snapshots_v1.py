"""Compare native primary-history transforms for predeclared causal probes.

Actual history ticks supply the join. Bit-exact local-chain comparisons are
independent of display interpolation and diagnostic double-precision FK. No
task evaluator, native graph generation clock or production repair is inferred.
"""
import argparse
import collections
import json
import math
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .audit_body_pose_history_v10 import verify_snapshot
from .native_rig_metadata_v1 import check as check_rig
from .readonly_pose_metrics_v1 import unit,rotate,multiply,conjugate,angle

CHAIN=('root_motion','pelvis','leg_upper_L','leg_lower_L','ankle_L','leg_upper_R','leg_lower_R','ankle_R')
UPPER=('spine_0','spine_1','spine_2','spine_3','neck_0','head_0')


def unique_snapshots(records,required):
    by_tick=collections.defaultdict(set)
    for tick,data in records:by_tick[tick].add(data)
    io.require(set(required)<=by_tick.keys(),'Every predeclared history tick required')
    io.require(all(len(values)==1 for values in by_tick.values()),'Ambiguous primary pose for one native history tick; preserve observations and refuse')
    return {tick:next(iter(values))for tick,values in sorted(by_tick.items())}


def snapshots(native,required):
    records=[];rigs={};seen=collections.Counter()
    for window in native['running_windows']:
        for row in window['rows']:
            io.require(row['pawn']==152 and row['pawn_wire_handle']==1654936,'Exact source pawn generation required')
            h=row['graph_fields']['_observed_body_pose_history'];rig=h['physical_rig_metadata'];check_rig(rig)
            io.require(h['bone_count']==len(rig['names']) and h['physical_bone_order_sha256']==rig['bone_order_sha256']
                and h['two_pass_equal']and h['body_and_eye_observed_in_same_recipe_pose_bracket'],'Complete coherent native rig/history required')
            rigs[rig['bone_order_sha256']]=rig
            for context in h['histories']:
                if context['mode']!=0:continue
                for entry in context['entries']:
                    s=entry['snapshot']
                    if not s['available']:continue
                    raw=verify_snapshot(s,bytes.fromhex(entry['value_hex']),h['bone_count'])
                    records.append((entry['tick'],raw));seen[entry['tick']]+=1
    io.require(len(rigs)==1,'One exact observed physical rig required')
    rig,=rigs.values();io.require(all(name in rig['names']for name in (*CHAIN,*UPPER)),'Every measured chain/upper-body bone required')
    return dict(rig=rig,poses=unique_snapshots(records,required),observations_per_tick=dict(seen))


def differences(a,b,names):
    io.require(len(a)==len(b)==len(names)*32,'Equal complete native local transform arrays required')
    result=[]
    for i,name in enumerate(names):
        x,y=a[i*32:(i+1)*32],b[i*32:(i+1)*32]
        if x==y:continue
        p,q=struct.unpack('<8f',x),struct.unpack('<8f',y)
        result.append(dict(bone=name,before_hex=x.hex(),after_hex=y.hex(),translation_error=math.dist(p[:3],q[:3]),
            scale_error=abs(p[3]-q[3]),rotation_error_degrees=angle(p[4:],q[4:]),
            quaternion_bits_equal=x[16:]==y[16:]))
    return result


def model_positions(data,names,parents):
    rows=list(struct.iter_unpack('<8f',data));io.require(len(rows)==len(names)==len(parents),'Complete FK rig required')
    positions=[];rotations=[];scales=[]
    for i,(row,parent)in enumerate(zip(rows,parents,strict=True)):
        io.require(parent==-1 or 0<=parent<i,'Parent-ordered acyclic physical rig required')
        if parent<0:p,q,s=list(row[:3]),unit(row[4:]),row[3]
        else:
            delta=rotate(rotations[parent],[v*scales[parent]for v in row[:3]])
            p=[a+b for a,b in zip(positions[parent],delta)];q=unit(multiply(rotations[parent],unit(row[4:])));s=scales[parent]*row[3]
        positions.append(p);rotations.append(q);scales.append(s)
    inverse=conjugate(rotations[0]);root=positions[0]
    return {name:rotate(inverse,[v-r for v,r in zip(position,root)])for name,position in zip(names,positions)}


def compare(left,right,required):
    a,b=left['rig'],right['rig']
    io.require(all(a[k]==b[k]for k in ('model_name','names','parents','bone_order_sha256')),'Exact named rig and parent topology required')
    common=sorted(left['poses'].keys()&right['poses'].keys());io.require(set(required)<=set(common),'All required paired native ticks required')
    rows=[]
    for tick in common:
        changed=differences(left['poses'][tick],right['poses'][tick],a['names']);changed_names={r['bone']for r in changed}
        rows.append(dict(tick=tick,required_tick=tick in required,changed_bones=changed,
            leg_chain_bit_exact=not changed_names.intersection(CHAIN),upper_body_changed=bool(changed_names.intersection(UPPER))))
    return dict(rows=rows,all_required_leg_chain_bit_exact=all(r['leg_chain_bit_exact']for r in rows if r['required_tick']),
        required_upper_body_response=any(r['upper_body_changed']for r in rows if r['required_tick']),
        required_leg_chain_response=any(not r['leg_chain_bit_exact']for r in rows if r['required_tick']),
        left_unpaired_ticks=sorted(left['poses'].keys()-right['poses'].keys()),right_unpaired_ticks=sorted(right['poses'].keys()-left['poses'].keys()))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in ('policy','out'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);pr,policy=io.document(args.policy);io.require(policy['schema']=='landing-task-causal-comparison-policy.v1','Predeclared causal policy required')
    tr,tasks=io.document(policy['task_inputs']['path']);io.require(tr==policy['task_inputs'],'Task proof changed')
    rr,retained=document(tasks['native']['path']);io.require(rr==tasks['native'],'Retained C5 observation changed')
    required=policy['required_snapshot_ticks'];data={'retained':snapshots(retained,required)};parents=[pr,tr,rr];captures=[]
    for entry in policy['entries']:
        out=Path(entry['out']);nr,native=document(out/'result.json');ar,audit=document(Path(str(out)+'.audit-result.json'))
        io.require(native['demo']==entry['candidate']and audit['state']=='complete_diagnostic_checked'and audit['observation']==nr
            and audit['plan']==entry['plan']and audit['all_requested_labels_present']and audit['all_source_phase_rows_cold_recomputed'],
            'Every case needs complete32-label seven-stage checked native observation')
        parents.extend((nr,ar));captures.append(dict(name=entry['name'],observation=nr,audit=ar,frames=audit['accepted_frames']))
        data[entry['name']]=snapshots(native,required)
    io.require(list(data)==['retained','baseline','aim_hold','landing_blend_hold'],'All three predeclared cases required')
    control=compare(data['retained'],data['baseline'],required);aim=compare(data['baseline'],data['aim_hold'],required)
    landing=compare(data['baseline'],data['landing_blend_hold'],required);refusals=[]
    if not control['all_required_leg_chain_bit_exact']:refusals.append('Fresh baseline leg chain differs from retained C5')
    if not aim['required_upper_body_response']:refusals.append('Held Aim inputs lack a measured upper-body response')
    fk={};all_steps={};rig=data['baseline']['rig']
    for name,state in data.items():
        positions={tick:model_positions(raw,rig['names'],rig['parents'])for tick,raw in state['poses'].items()}
        ticks=list(positions)
        all_steps[name]=[dict(before=a,after=b,chain_steps={bone:math.dist(positions[a][bone],positions[b][bone])for bone in CHAIN})
            for a,b in zip(ticks,ticks[1:])if b==a+1]
        target,=[r for r in all_steps[name]if(r['before'],r['after'])==(137101,137102)]
        fk[name]=target['chain_steps']
    report=dict(schema='landing-task-causal-snapshot-comparison.v1',producer=io.pin(__file__),policy=pr,task_inputs=tr,
        retained_native=rr,captures=captures,baseline_control=control,aim_probe=aim,landing_blend_probe=landing,
        rig=rig,required_ticks=required,native_join_clock='Exact mode0 history tick; no fitted label or display offset',
        diagnostic_double_precision_fk_steps=fk,diagnostic_all_adjacent_primary_fk_steps=all_steps,
        fk_is_not_an_animation_task_evaluator=True,
        validity_refusals=refusals,causal_inference_valid_for_selected_inputs_and_ticks=not refusals,
        aim_probe_has_no_leg_chain_effect_on_required_ticks=not refusals and aim['all_required_leg_chain_bit_exact'],
        landing_blend_probe_has_leg_chain_effect=not refusals and landing['required_leg_chain_response'],
        held_inputs_are_deliberately_counterfactual=True,production_fix_qualified=False,existing130references_preserved=True,
        thresholds_changed=False,calibration_admission=False,conversion_qualified=False,promoted=False)
    io.require(all(io.pin(r['path'])==r for r in parents),'Causal report parent changed')
    io.require(args.out.is_absolute()and args.out.is_relative_to(io.SCRATCH)and not args.out.exists(),'Fresh Dockcase comparison required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    with args.out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),validity_refusals=refusals,
        aim_has_no_leg_chain_effect=report['aim_probe_has_no_leg_chain_effect_on_required_ticks'],
        landing_blend_has_leg_chain_effect=report['landing_blend_probe_has_leg_chain_effect'],diagnostic_ankle_steps={k:v['ankle_R']for k,v in fk.items()})))


if __name__=='__main__':main()
