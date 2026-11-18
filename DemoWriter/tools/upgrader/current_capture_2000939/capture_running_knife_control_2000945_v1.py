"""Probe current T knife motion/recording with independently checked agent selection."""
import argparse
from pathlib import Path
from .capture_mp9_native_control_2000943_v1 import main as capture
from .readonly_pose_2000945_v1 import OwnedReader
from .running_knife_seam_control_2000945_v1 import run,prepare_agent,prepare_agent_resource_literal,prepare_agent_from_map


def main():
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--model-method',choices=['builtin','resource-literal','map-default'],default='builtin')
    p.add_argument('--recording-kind',choices=['sourcetv','client']);a=p.parse_args()
    single=a.model_method=='builtin'
    def execute():
        return capture(['--out',str(a.out),'--weapons','ak47','--team','2'],reader_class=OwnedReader,
            capture_family='2000945',control_runner=run,
            prepare_runner={'builtin':prepare_agent,'resource-literal':prepare_agent_resource_literal,
                            'map-default':prepare_agent_from_map}[a.model_method],
            adapter_source=Path(__file__),maxplayers=1 if single else None,
            recording_kind=a.recording_kind or('client'if single else'sourcetv'))
    if a.model_method=='map-default':
        from .owned_nuke_agent_config_2000945_v1 import installed
        with installed(a.out.with_name(a.out.name+'-map-config')):
            return execute()
    return execute()


if __name__=='__main__':raise SystemExit(main())
