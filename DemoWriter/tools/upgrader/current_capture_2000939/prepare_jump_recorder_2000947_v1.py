"""Extend normal console inputs with jump press/release; preserve other guards."""
import argparse
import ast
import json
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port.prepare_history_audits_2000947_v1 import emit


class RemoveJumpRelease(ast.NodeTransformer):
    def visit_Tuple(self,node):
        node=self.generic_visit(node)
        node.elts=[e for e in node.elts if not(isinstance(e,ast.Constant)and e.value=='-jump')]
        return node


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase source receipt required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));root=Path(__file__).parent;outputs=[]
    old=root/'planned_weapon_control_2000947_v9.py';original=old.read_text(encoding='utf8')
    marker="'-turnleft','-turnright')"
    io.require(original.count(marker)==1,'One explicit release list required')
    text=original.replace(marker,"'-turnleft','-turnright','-jump')")
    io.require(ast.dump(RemoveJumpRelease().visit(ast.parse(text)))==ast.dump(ast.parse(original)),
               'Jump extension changed existing scheduling or ownership guards')
    outputs.append(dict(previous_source=io.pin(old),source=emit(root/'planned_weapon_control_2000947_v10.py',text)))
    old=root/'capture_planned_weapon_control_2000947_v9.py';original=old.read_text(encoding='utf8')
    text=original.replace('planned_weapon_control_2000947_v9','planned_weapon_control_2000947_v10')
    io.require(ast.dump(ast.parse(text.replace('planned_weapon_control_2000947_v10','planned_weapon_control_2000947_v9')))==ast.dump(ast.parse(original)),
               'Capture change exceeds the normal-input runner binding')
    outputs.append(dict(previous_source=io.pin(old),source=emit(root/'capture_planned_weapon_control_2000947_v10.py',text)))
    result=dict(schema='normal-jump-control-recorder-extension.2000947.v1',producer=io.pin(__file__),outputs=outputs,
        added_commands=['+jump','-jump'],jump_released_on_every_case_and_error=True,other_guards_unchanged=True,
        native_execution=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(io.pin(a.out)))


if __name__=='__main__':main()
