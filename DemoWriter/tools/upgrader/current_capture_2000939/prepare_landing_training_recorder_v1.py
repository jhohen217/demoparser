"""Extend the bounded normal yaw axis to256units for source coverage.

Every source window must still pass the unchanged5degree packet-eye-step
rule before native poses are collected. No seam limit or native read changes.
"""
import argparse
import ast
import json
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port.prepare_history_audits_2000947_v1 import emit


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase recorder extension receipt required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));root=Path(__file__).parent;outputs=[]
    old=root/'planned_weapon_control_2000947_v10.py';original=old.read_text(encoding='utf8')
    marker='abs(float(match[1]))<=128';io.require(original.count(marker)==1,'One explicit bounded analog input required')
    text=original.replace(marker,'abs(float(match[1]))<=256')
    io.require(ast.dump(ast.parse(text.replace('abs(float(match[1]))<=256',marker)))==ast.dump(ast.parse(original)),
               'Existing normal-input scheduling and cleanup must be unchanged')
    outputs.append(dict(previous_source=io.pin(old),source=emit(root/'planned_weapon_control_2000947_v11.py',text)))
    old=root/'capture_planned_weapon_control_2000947_v10.py';original=old.read_text(encoding='utf8')
    text=original.replace('planned_weapon_control_2000947_v10','planned_weapon_control_2000947_v11')
    outputs.append(dict(previous_source=io.pin(old),source=emit(root/'capture_planned_weapon_control_2000947_v11.py',text)))
    result=dict(schema='landing-normal-axis-recorder-extension.v1',producer=io.pin(__file__),outputs=outputs,
        normal_console_only=True,maximum_axis_units=256,source_eye_step_limit_degrees=5,
        source_preflight_required_before_pose_capture=True,native_measurements_changed=False,seam_limits_changed=False,
        native_execution=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(io.pin(a.out)))


if __name__=='__main__':main()
