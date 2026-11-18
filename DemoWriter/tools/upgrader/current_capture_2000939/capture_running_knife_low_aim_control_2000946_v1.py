"""Capture current genuine aim-varying knife controls; no model override or frames."""
import argparse
from pathlib import Path
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_pose_2000946_v1 import OwnedReader
from .running_knife_low_aim_control_2000946_v1 import run


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    return capture(['--out',str(args.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,
        capture_family='2000946',control_runner=run,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
