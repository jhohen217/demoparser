"""Keep the seam math and full scope while reading complete nine-window data."""
import argparse
import ast
import json
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .prepare_history_audits_2000947_v1 import emit,substitute

MODULES={'calibrate_component_observer_seams_v7':'calibrate_component_observer_seams_v8',
         'compare_component_observer_seams_v7':'compare_component_observer_seams_v8',
         'component_seam_dataset_v9':'component_seam_dataset_v10'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase policy receipt required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,));root=Path(__file__).parents[1];outputs=[]
    for old,new in list(MODULES.items())[:2]:
        previous=root/(old+'.py');original=previous.read_text(encoding='utf8');text=substitute(original,MODULES)
        io.require(ast.dump(ast.parse(substitute(text,{b:a for a,b in MODULES.items()})))==ast.dump(ast.parse(original)),
                   'Policy change exceeds complete-window dataset binding')
        outputs.append(dict(previous_source=io.pin(previous),source=emit(root/(new+'.py'),text),original_ast_after_binding_projection=True))
    result=dict(schema='complete-window-seam-policy-port.2000947.v1',producer=io.pin(__file__),outputs=outputs,
                numerical_policy_changed=False,independent_pairs=207,candidate_pairs=19,conversion_qualified=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps(io.pin(a.out)))

if __name__=='__main__':main()
