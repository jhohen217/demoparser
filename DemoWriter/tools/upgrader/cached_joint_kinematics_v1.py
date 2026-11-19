"""Diagnose cached local chains against native root-relative named joints.

Procedural eye and twist outputs are retained separately. This is neither a
replacement seam metric nor a claim that every physical bone is reconstructed.
"""
import argparse
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from .diagnose_source_sampled_seams_v1 import records
from .readonly_pose_metrics_v1 import JOINTS, angle, multiply, relative_records, rotate, unit


def forward(local, parents):
    io.require(0 < len(local) == len(parents) <= 256, 'Complete bounded local skeleton required')
    result = []
    for index, (value, parent) in enumerate(zip(local, parents)):
        io.require(len(value)==8 and all(math.isfinite(v) for v in value)
                   and type(parent)is int and -1<=parent<index and value[3]>0,
                   'Finite parent-ordered transform required')
        unit(value[4:])
        if parent==-1:
            result.append(tuple(value)); continue
        previous=result[parent]
        offset=rotate(unit(previous[4:]), [v*previous[3] for v in value[:3]])
        result.append(tuple([previous[i]+offset[i] for i in range(3)]
                            +[previous[3]*value[3]]+multiply(previous[4:],value[4:])))
    return result


def compare(row):
    history=row['graph_fields']['_observed_body_pose_history'];rig=history['physical_rig_metadata']
    names,parents=rig['names'],rig['parents']
    local=records(history['cached_output']['transforms_hex'])
    io.require(len(names)==len(local) and len(set(names))==len(names), 'Exact unique physical rig required')
    predicted=relative_records(dict(records=forward(local,parents)))
    actual=relative_records(dict(records=records(history['physical_transforms_hex'])))
    errors=[dict(bone=name,position_error=math.dist(a[0],b[0]),angle_error_degrees=angle(a[1],b[1]))
            for name,a,b in zip(names,predicted,actual)]
    joints=[r for r in errors if r['bone']in JOINTS]
    io.require(bool(joints), 'Named joint diagnostics required')
    return dict(label=row['demo_label'],client_frame=row['client_frame'],all_bone_errors=errors,
                maximum_named_joint_position_error=max(r['position_error'] for r in joints),
                maximum_named_joint_angle_error_degrees=max(r['angle_error_degrees']for r in joints))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--observation',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv);ref,native=document(args.observation)
    io.require(native['owned_process_closed'] and native['process_exit_code']==0 and not native['failures'],
               'Closed successful native observation required')
    rows=[compare(row)for window in native['running_windows']for row in window['rows']]
    io.require(rows and args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(),'Fresh Dockcase joint diagnostic required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    first={}
    for row in rows:first.setdefault(row['label'],row)
    result=dict(schema='cached-local-chain-native-joint-diagnostic.v1',producer=io.pin(__file__),
        observation=ref,observations=len(rows),first_per_label=list(first.values()),
        maximum_named_joint_position_error=max(r['maximum_named_joint_position_error']for r in rows),
        maximum_named_joint_angle_error_degrees=max(r['maximum_named_joint_angle_error_degrees']for r in rows),
        every_native_named_joint_checked=True,all_physical_bone_errors_retained=True,
        procedural_eye_and_twist_equivalence_claimed=False,existing_seam_metrics_replaced=False,
        source_pose_accuracy_qualified=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='')as stream:
        json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),observations=len(rows),
        maximum_joint_position_error=result['maximum_named_joint_position_error'],
        maximum_joint_angle_error=result['maximum_named_joint_angle_error_degrees'])))


if __name__=='__main__':main()
