"""Additive no-image ownership lifecycle; fresh private path, no recorder API."""
import importlib.util,sys,json
from pathlib import Path
ROOT=Path('C:/demoparser/DemoWriter')
BASE=ROOT/'reports/presentation-debug-20260930/body-predicate-diagnostic-14188-v1-20261001/owned_body_helper_14188_v1.py'
PRIVATE=Path('C:/temp/corrected-wa-noimage-14188-v1')
def load_helper():
    s=importlib.util.spec_from_file_location('existing_body_owned_noimage',BASE);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    # The pinned plan binds this wrapper and the complete original helper chain.
    # Loading constructs APIs only. The unchanged read_profile_source invokes
    # full installed-image verification in actual preflight AND launch.
    helper=m.load_helper()
    helper.PRIVATE_DIR=PRIVATE;helper.LOOKAT=PRIVATE/'lookat.txt'
    helper.HOOK_LOG=PRIVATE/'unused-recorder.log';helper.HOOK_OUTPUT=PRIVATE/'unused-recorder.jsonl'
    return helper
def main():
    helper=load_helper();a=helper.build_parser().parse_args();helper.validate_args(a)
    if a.cmd not in ('preflight','launch','seek','finish'):raise SystemExit('No recorder, image, injection, or pose command supported')
    if a.cmd=='finish' and helper.base.game_processes():raise SystemExit('Finish is restoration only after strict game-process absence; gentle quit belongs to the owned adapter')
    if a.cmd=='preflight':helper.cmd_preflight(a)
    else:getattr(helper,'cmd_'+a.cmd)(a)
if __name__=='__main__':main()
