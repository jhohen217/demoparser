"""Add bounded normal pitch input without changing scheduling or seam rules."""
import argparse
import ast
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..port.prepare_history_audits_2000947_v1 import emit


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase normal-axis extension receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    root = Path(__file__).parent
    old = root/'planned_weapon_control_2000947_v11.py'
    original = old.read_text(encoding='utf8')
    changes = [("r'yaw (", "r'(?:yaw|pitch) ("),
               ("plan.get('view_input')=='ordinary_relative_yaw_axis'",
                "plan.get('view_input')in('ordinary_relative_yaw_axis','ordinary_relative_yaw_pitch_axes')")]
    text = original
    for before, after in changes:
        io.require(text.count(before) == 1, 'One explicit original normal-input declaration required')
        text = text.replace(before, after)
    restored = text
    for before, after in reversed(changes):
        restored = restored.replace(after, before)
    io.require(ast.dump(ast.parse(restored)) == ast.dump(ast.parse(original)),
               'All scheduling, releases, numeric bounds and action checks must remain unchanged')
    outputs = [dict(previous=io.pin(old), source=emit(root/'planned_weapon_control_2000947_v12.py', text))]
    old = root/'capture_planned_weapon_control_2000947_v11.py'
    text = old.read_text(encoding='utf8').replace('planned_weapon_control_2000947_v11',
                                               'planned_weapon_control_2000947_v12')
    before = "        report['relative_yaw_axis_help']=exchange(send,read,['help yaw'])[-8192:]"
    io.require(text.count(before) == 1, 'Original console help observation required')
    text = text.replace(before, before+"\n        report['relative_pitch_axis_help']=exchange(send,read,['help pitch'])[-8192:]")
    outputs.append(dict(previous=io.pin(old), source=emit(root/'capture_planned_weapon_control_2000947_v12.py', text)))
    result = dict(schema='normal-pitch-control-recorder-extension.v1', producer=io.pin(__file__),
                  outputs=outputs, ordinary_console_only=True, maximum_axis_units=256,
                  original_source_eye_step_limit_degrees=5, original_repeat_limit=8,
                  source_and_native_preflight_required=True, native_measurements_changed=False,
                  seam_limits_changed=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(args.out)))


if __name__ == '__main__':
    main()
