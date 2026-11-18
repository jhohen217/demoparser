"""Current-build body/weapon cache checks through the shared owned host.

Advanced ABI-dependent readers remain unavailable until independently ported.
This entry point admits basic paired poses, observer targets and exact seeks.
"""
import sys
from pathlib import Path
from .capture_readonly_pose_2000943_v1 import main as capture
from .readonly_pose_2000945_v1 import OwnedReader
from .readonly_observer_modes_2000945_v1 import validate_observer_modes

ALLOWED={'--out','--ticks','--demo','--sha256','--follow-player','--only-pawn',
         '--settle','--skip-owner-inventory','--fast','--exact-seek','--seek-timescale',
         '--observer-modes','--fps-limit'}


def checked_arguments(argv):
    for arg in argv:
        if arg.startswith('--') and arg.split('=',1)[0] not in ALLOWED:
            raise ValueError('Unqualified current-build capture option: '+arg)
    if '--skip-owner-inventory' not in argv:
        raise ValueError('Current capture requires --skip-owner-inventory')
    return argv


def main(argv=None):
    return capture(checked_arguments(list(sys.argv[1:] if argv is None else argv)),
                   reader_class=OwnedReader,observer_validator=validate_observer_modes,
                   capture_family='2000945',adapter_source=Path(__file__),
                   adapter_dependencies=[Path(__file__).with_name('readonly_scene_owner_2000945_v1.py')])


if __name__=='__main__':raise SystemExit(main())
