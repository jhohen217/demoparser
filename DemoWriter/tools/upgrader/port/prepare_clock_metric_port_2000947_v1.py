"""Bind identical paired-clock layouts to unchanged observer-time formulas.

The running capture policy stays untouched. This fixes a historical annotation
schema-label check, not native timing, metric values, limits or source bins.
"""
import argparse
import ast
import json
from pathlib import Path

from .prepare_history_audits_2000947_v1 import emit, substitute
from ..current_capture_2000938 import destination_dockcase_v1 as io


def functions(text,names):
    nodes=[node for node in ast.parse(text).body if isinstance(node,ast.FunctionDef) and node.name in names]
    io.require({node.name for node in nodes}==set(names),'Exact original pure function set required')
    return '\n\n\n'.join(ast.get_source_segment(text,node) for node in nodes)+'\n'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),'Fresh Dockcase receipt required')
    io.ordinary_path(args.out.parent,(io.SCRATCH,));root=Path(__file__).parents[1];outputs=[]
    def output(before,after,text):
        outputs.append(dict(previous_source=io.pin(root/before),source=emit(root/after,text)))
    before='paired_clock_sampling_diagnostic_v1.py'
    text='"""Read either explicit identical paired-observer clock annotation format."""\nimport math\nfrom .current_capture_2000938 import destination_dockcase_v1 as io\nMETRICS='+repr(('world_root_step','root_relative_max_bone_step','root_relative_max_angle_degrees','root_relative_max_joint_step','root_relative_max_joint_angle_degrees'))+'\n\n'
    text+=functions((root/before).read_text(encoding='utf8'),{'clock','describe_pair'})
    text=text.replace("value['schema']=='paired-observation-global-clock.2000946.v1'", "value['schema'] in ('paired-observation-global-clock.2000946.v1','paired-observation-global-clock.2000947.v1')")
    output(before,'paired_clock_sampling_diagnostic_2000947_v1.py',text)
    before='observer_time_seam_metrics_v1.py'
    output(before,'observer_time_seam_metrics_v2.py',(root/before).read_text(encoding='utf8').replace('from .paired_clock_sampling_diagnostic_v1 import','from .paired_clock_sampling_diagnostic_2000947_v1 import'))
    before='component_seam_dataset_v2.py'
    text='"""Unchanged source-direction grouping with the current clock-format binding."""\nimport math\nfrom .current_capture_2000938 import destination_dockcase_v1 as io\nfrom .native_label_seam_screen_v1 import boundary_rows\nfrom .observer_time_seam_metrics_v2 import measure\n\n'
    text+=functions((root/before).read_text(encoding='utf8'),{'direction','measured_rows'})
    output(before,'component_source_direction_metrics_2000947_v1.py',text)
    before='component_seam_dataset_v7.py'
    text='''"""Preserve complete source/phase loading; bind the current clock label for rates."""
import bisect
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .component_seam_dataset_v7 import load_audit, complete_partitions, direction, AIM_BINS
from .component_seam_dataset_v7 import dependencies as original_dependencies
from .source_sampled_aim_v3 import step
from . import component_source_direction_metrics_2000947_v1 as previous

def dependencies():
    return original_dependencies()+[io.pin(Path(__file__).with_name(name)) for name in
        ('component_seam_dataset_v7.py','paired_clock_sampling_diagnostic_2000947_v1.py',
         'observer_time_seam_metrics_v2.py','component_source_direction_metrics_2000947_v1.py')]

def check_dependencies(expected):
    io.require(expected == dependencies(), 'Frozen current clock-format dataset dependencies changed')

'''+functions((root/before).read_text(encoding='utf8'),{'measured_rows'})
    output(before,'component_seam_dataset_v8.py',text)
    mapping={'calibrate_component_observer_seams_v5':'calibrate_component_observer_seams_v6',
             'compare_component_observer_seams_v5':'compare_component_observer_seams_v6',
             'component_seam_dataset_v7':'component_seam_dataset_v8','observer_time_seam_metrics_v1':'observer_time_seam_metrics_v2'}
    for before,after in [('calibrate_component_observer_seams_v5.py','calibrate_component_observer_seams_v6.py'),
                         ('compare_component_observer_seams_v5.py','compare_component_observer_seams_v6.py')]:
        output(before,after,substitute((root/before).read_text(encoding='utf8'),mapping))
    value=dict(schema='observer-clock-schema-binding-port.2000947.v1',producer=io.pin(__file__),outputs=outputs,
        accepted_identical_clock_formats=['paired-observation-global-clock.2000946.v1','paired-observation-global-clock.2000947.v1'],
        native_observations_changed=False,rate_formulas_changed=False,thresholds_changed=False,
        source_eligibility_changed=False,source_phase_loader_changed=False,native_execution=False,conversion_qualified=False)
    with args.out.open('x',encoding='utf8',newline='') as f:json.dump(value,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(args.out),sources=len(outputs))))


if __name__=='__main__':
    main()
