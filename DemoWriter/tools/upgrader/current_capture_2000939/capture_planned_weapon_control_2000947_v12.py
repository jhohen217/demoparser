"""Record an independent normal-console control with loaded primitive type proof."""
import argparse
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_pose_2000947_v1 import OwnedReader
from .planned_weapon_control_2000947_v12 import run,validate
from .qualify_simulation_primitive_types_2000947_v1 import inspect_types


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    ref,plan=io.document(a.plan);validate(plan)
    def prepare(observer,send,read,report,save):
        from .owned_frame_time_2000943_v1 import exchange
        report['relative_yaw_axis_help']=exchange(send,read,['help yaw'])[-8192:]
        report['relative_pitch_axis_help']=exchange(send,read,['help pitch'])[-8192:]
        proof,_=inspect_types(observer,a.out/'schema-primitive-types.json')
        report['simulation_primitive_type_proof']=proof;save()
    def runner(observer,send,read,report,save):return run(observer,send,read,report,save,plan,ref)
    return capture(['--out',str(a.out),'--weapons',plan['weapon'],'--team',str(plan['team'])],reader_class=OwnedReader,
        capture_family='2000947',control_runner=runner,prepare_runner=prepare,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
