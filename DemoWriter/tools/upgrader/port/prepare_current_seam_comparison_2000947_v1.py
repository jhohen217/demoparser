"""Bind the unchanged seam policy to explicit dual-admission source loading."""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .prepare_history_audits_2000947_v1 import emit, substitute


MODULES = {'calibrate_component_observer_seams_v6': 'calibrate_component_observer_seams_v7',
           'compare_component_observer_seams_v6': 'compare_component_observer_seams_v7',
           'component_seam_dataset_v8': 'component_seam_dataset_v9',
           'capture_equivalence_2000947_v1': 'capture_equivalence_2000947_v2'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase comparison-port receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    root = Path(__file__).parents[1]
    outputs = []
    for old, new in list(MODULES.items())[:2]:
        previous = root/(old+'.py')
        original = previous.read_text(encoding='utf8')
        text = substitute(original, MODULES)
        reverse = substitute(text, {b:a for a,b in MODULES.items()})
        io.require(ast.dump(ast.parse(original)) == ast.dump(ast.parse(reverse)),
                   'Comparison changes exceed explicit audit/collector producer links')
        outputs.append(dict(previous_source=io.pin(previous),source=emit(root/(new+'.py'),text),
                            original_ast_after_binding_projection=True))
    result = dict(schema='dual-admission-seam-policy-port.2000947.v1',producer=io.pin(__file__),outputs=outputs,
                  numerical_policy_changed=False,calibration_sealed=False,independent_pairs=207,candidate_pairs=19,
                  observations_relabelled=False,native_execution=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__ == '__main__':
    main()
