"""Complete model/point-scene census through the unchanged owned capture host."""
import argparse
from pathlib import Path
import sys

from .capture_readonly_pose_step_2000946_v4 import main as capture
from .readonly_scene_binding_census_2000947_v2 import CensusReader
from .readonly_observer_modes_2000947_v1 import validate_observer_modes
from .validate_recorded_reference_2000947_v1 import validate
from ..current_capture_2000938 import destination_dockcase_v1 as io


def main(argv=None):
    args=list(sys.argv[1:] if argv is None else argv)
    parser=argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--demo',type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--control-recording',type=Path)
    parser.add_argument('--ticks',type=int,nargs='+',required=True)
    parser.add_argument('--paired-owner-inventory',action='store_true',required=True)
    parser.add_argument('--fast',action='store_true',required=True)
    parser.add_argument('--exact-seek',action='store_true',required=True)
    parser.add_argument('--fps-limit',type=int,choices=(30,),required=True)
    parser.add_argument('--fps-restore-from',type=Path)
    selected=parser.parse_args(args)
    io.require(1<=len(selected.ticks)<=5,'At most five explicit paused census labels required')
    here=Path(__file__).parent
    dependencies=[here/name for name in ('readonly_scene_binding_census_2000947_v1.py','readonly_pose_2000947_v1.py',
        'readonly_scene_owner_2000947_v1.py','readonly_task_resources_2000947_v1.py','capture_readonly_pose_step_2000946_v4.py',
        'readonly_observer_modes_2000947_v1.py','validate_recorded_reference_2000947_v1.py',
        'validate_recorded_reference_2000946_v2.py','validate_recorded_reference_2000946_v1.py')]
    dependencies += [here.parent/'readonly_scene_metadata_v1.py',here.parent/'profiles/task_resource_bindings_2000947.json',
                     here.parent/'profiles/observer_modes_2000947.json']
    return capture(args,reader_class=CensusReader,observer_validator=validate_observer_modes,
        capture_family='2000947',adapter_source=Path(__file__),adapter_dependencies=dependencies,
        task_readers={},recording_validator=validate)


if __name__=='__main__': raise SystemExit(main())
