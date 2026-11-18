"""Record a genuine current Balkan knife control using stock map configuration."""
import argparse
from pathlib import Path
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_pose_2000946_v1 import OwnedReader
from .running_knife_seam_control_2000946_v1 import run,prepare_agent_from_base
from .owned_nuke_base_config_2000946_v1 import installed


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--out',type=Path,required=True);args=parser.parse_args(argv)
    with installed(args.out.with_name(args.out.name+'-base-config')):
        return capture(['--out',str(args.out),'--weapons','ak47','--team','2'],
            reader_class=OwnedReader,capture_family='2000946',control_runner=run,
            prepare_runner=prepare_agent_from_base,adapter_source=Path(__file__),recording_kind='sourcetv')


if __name__=='__main__':raise SystemExit(main())
