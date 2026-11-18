"""Record a genuine current T knife-motion seam reference using ordinary input."""
import argparse
from pathlib import Path
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_pose_2000945_v1 import OwnedReader
from .running_knife_seam_control_2000945_v1 import run


def main():
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,
        capture_family='2000945',control_runner=run,adapter_source=Path(__file__))


if __name__=='__main__':raise SystemExit(main())
