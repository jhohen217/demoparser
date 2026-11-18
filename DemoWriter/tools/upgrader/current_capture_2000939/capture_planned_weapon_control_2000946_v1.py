"""Capture a planned normal-console weapon control as genuine SourceTV."""
import argparse
from pathlib import Path
from ..current_capture_2000938 import destination_dockcase_v1 as io
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_pose_2000946_v1 import OwnedReader
from .planned_weapon_control_2000946_v1 import run,validate


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    ref,plan=io.document(a.plan);validate(plan)
    def runner(observer,send,read,report,save):return run(observer,send,read,report,save,plan,ref)
    return capture(['--out',str(a.out),'--weapons',plan['weapon'],'--team',str(plan['team'])],reader_class=OwnedReader,
        capture_family='2000946',control_runner=runner,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
