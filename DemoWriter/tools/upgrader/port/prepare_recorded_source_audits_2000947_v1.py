"""Keep recorded source eligibility logic; bind the actual current-build receipt."""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .prepare_history_audits_2000947_v1 import emit


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase source-audit port receipt required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,))
    root = Path(__file__).parents[1]/'current_capture_2000939'
    outputs = []
    for old,new in [('audit_planned_control_timeline_2000946_v2','audit_planned_control_timeline_2000947_v1'),
                    ('audit_planned_control_motion_2000946_v1','audit_planned_control_motion_2000947_v1')]:
        previous = root/(old+'.py')
        original = previous.read_text(encoding='utf8')
        text = original.replace('2000946','2000947')
        io.require(ast.dump(ast.parse(text.replace('2000947','2000946'))) == ast.dump(ast.parse(original)),
                   'Source audit changes exceed current build schema binding')
        outputs.append(dict(previous_source=io.pin(previous),source=emit(root/(new+'.py'),text),
                            original_ast_after_schema_projection=True))
    result = dict(schema='recorded-source-audit-port.2000947.v1',producer=io.pin(__file__),outputs=outputs,
                  source_eligibility_changed=False,source_clock_offset_added=False,
                  native_pose_execution=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__ == '__main__':
    main()
