"""Additive flags for the unchanged current842C passive producer; import is inert.

This preserves the V2 fresh-owner/image/source/config/output guards. It only
enables three existing schema-qualified observers. Held snapshots may have zero
import calls; forwarded-input measurement requires separate pre-step arming.
"""
from pathlib import Path
import argparse,importlib.util,sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
parent=load(HERE/'owned_passive_pose_helper_14188_v2.py','context_parent_passive_v2')
require=parent.require;sha=parent.sha;ROOT=parent.ROOT;INPUTS=parent.INPUTS;INPUTS_SHA=parent.INPUTS_SHA
SOURCE_ROOT=Path('H:/ag2-parity/native-finalization-20260930/ag2-actual-import-v8-json-serialization-candidate/src')
PINS={'render_pose.rs':'9E328D8C0A727327D00F57F2CA328DC3C6AEB47195FC11A6EFB441ECE6444BFB','pose_recorder.rs':'7D7BBC0F4E6B3A38F5E6E4C82CF3F229739F6E1D77E1C82B938E5BDC93BB7D65','recipe_import_trace.rs':'370BCE1F3C838525892F4EF3EC12EA1C6B26F9B05228582237D4AF622BB8A91D','resident_ag2.rs':'16C3E870DD87FC2BD51FE4146ADD0892535AFF351346A46D04199BADA9CDAB9E'}
CLIENT_SHA='9ddf30d68b8ef66607783d418c4f74a6004cf2104572e6c630625e52c1c1202d'
FLAGS=('record_pose_weapon on','record_pose_ag2 on','record_pose_import on')
def verify_static():
    require(sha(Path(parent.__file__))=='699B8238C64646487B9E33A8898A90B20FCC57AC2410678479E960D6AA816BF6','Frozen V2 adapter changed')
    pins=parent.verify_static()
    for name,h in PINS.items():require(sha(SOURCE_ROOT/name)==h,'Current observer source changed: '+name)
    render=(SOURCE_ROOT/'render_pose.rs').read_text();trace=(SOURCE_ROOT/'recipe_import_trace.rs').read_text()
    profile=render.split('const P9DDF_PROFILE: HookProfile = HookProfile {',1)[1].split('};',1)[0]
    require('render_rva: 0x00ac_1560,' in profile and CLIENT_SHA in render,'Current renderer hash/RVA pair absent')
    for table in ('RESIDENT_AG2_PROFILE_CLIENTS','WEAPON_PROFILE_CLIENTS'):
        section=render.split('const '+table,1)[1].split('];',1)[0];require('(P9DDF_PROFILE.render_rva, P9DDF_CLIENT_SHA256)' in section,'Current observer profile not admitted: '+table)
    require(CLIENT_SHA in trace and 'const CLIENT_RVA: usize = 0x0092_cbd0;' in trace and 'const WRAPPER_RVA: usize = 0x012e_0a00;' in trace and 'const PARSER_RVA: usize = 0x012f_ef70;' in trace,'Current import observer entry contract changed')
    return pins
def append_observers(config):
    require(type(config) is str,'Config must be literal text');lines=config.splitlines()
    require(lines[:3]==['mode off','record_poses on','record_stride tick'] and len(lines)==5,'Only original exacttarget tick config may enable observers')
    require(lines[3].startswith('record_pose_stop_after_server_tick ') and lines[4].startswith('record_pose_full_handle '),'Cutoff/target contract absent')
    return config.rstrip('\n')+'\n'+'\n'.join(FLAGS)+'\n'
def load_helper(path,digest):
    verify_static();m=parent.load_helper(path,digest);original=m.tick_config
    def observed_config(t,h):return append_observers(original(t,h))
    m.tick_config=observed_config
    original_launch=m.cmd_launch
    def launch(a):
        verify_static();original_launch(a);session=m.Session(a.out,a.port);session.assert_owned()
        session.data['current_context_observer_adapter']={'path':str(Path(__file__).resolve()),'sha256':sha(__file__),'parent_sha256':sha(parent.__file__),'flags':list(FLAGS),'client_sha256':CLIENT_SHA,'renderer_rva':'0xac1560','source_pins':PINS,'scope':'samecallback active weapon and resident taskbytes; separate pre-step import measurement required','images':0};session.save()
    m.cmd_launch=launch
    return m
def main():
    p=argparse.ArgumentParser(add_help=False);p.add_argument('--demo',required=True);p.add_argument('--demo-sha256',required=True);a,_=p.parse_known_args()
    m=load_helper(a.demo,a.demo_sha256);args=m.build_parser().parse_args();m.validate_args(args)
    require(args.cmd in ('preflight','launch','inject','seek','snapshot','finish'),'Only inherited narrow owned commands admitted')
    if args.cmd=='snapshot':require(args.already_paused and args.target_handle is not None,'Held context snapshot requires paused exact target')
    getattr(m,'cmd_'+args.cmd)(args)
if __name__=='__main__':main()
