"""Additive explicit-demo adapter for the unchanged current14188 passive producer.

Import is inert. No old session/manifest is relabelled. Every command uses a
fresh adapter-owned session and the explicit new candidate path/SHA. No new ABI.
"""
from pathlib import Path
import argparse,hashlib,importlib.util,json,re,sys
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
INPUTS=HERE/'passive-recorder-inputs-v3.json'
INPUTS_SHA='A4145E495AD1E8CF3C00F8FDE2838082A544841E6E19493FBEFDBDEEAA8DA27E'
SOURCE=Path('H:/ag2-parity/native-finalization-20260930/owned-native-import-run-14188-cpu-v9-v8-producer-bound/inputs/helper/ag2-current-native-pose-capture.py')

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def verify_static():
    require(sha(INPUTS)==INPUTS_SHA,'Passive input receipt differs')
    pins=json.loads(INPUTS.read_text());manifest=pins['package_manifest'];require(sha(manifest['path'])==manifest['sha256'],'Original producer package manifest differs')
    for p,h in pins['files'].items():require(sha(p)==h,'Frozen passive producer input differs: '+p)
    return pins

def verify_installed_all7():
    pins=verify_static();row=pins['installed_all7_manifest'];require(sha(row['path'])==row['sha256'],'Installed manifest changed')
    manifest=json.loads(Path(row['path']).read_text());require(manifest['current_build']=='1.41.8.8/2000922/rev11064488' and len(manifest['files'])==7,'Current all7 manifest scope differs')
    for x in manifest['files']:require(sha(x['source'])==x['sha256'] and sha(x['snapshot'])==x['sha256'],'Installed current image changed: '+x['source'])
    return {'installed_all7_verified':True,'manifest_sha256':row['sha256']}

def admit_candidate(path,digest):
    p=Path(path)
    require(p.is_absolute() and p.resolve()==p and p.is_relative_to(ROOT) and p.is_file() and p.suffix.lower()=='.dem','Exact workspace candidate path required')
    require(not any(a.exists() and a.stat().st_file_attributes&0x400 for a in [p,*p.parents]),'Candidate reparse ancestry blocked')
    require(re.fullmatch(r'[A-Fa-f0-9]{64}',digest or '') is not None and sha(p)==digest.upper(),'Explicit new candidate SHA differs')
    return p,digest.lower()

def load_helper(path,digest):
    verify_static();candidate,pin=admit_candidate(path,digest)
    s=importlib.util.spec_from_file_location('explicit_candidate_passive_14188',SOURCE);m=importlib.util.module_from_spec(s);sys.modules[s.name]=m;s.loader.exec_module(m)
    # New caller admission replaces only the original genuine-demo path gate.
    # Image/signature/source/seal/session/owner/config/output checks stay original.
    def verify_new_demo(p,h):require(Path(p)==candidate and h.lower()==pin,'Candidate differs from explicit new adapter admission')
    m.verify_demo_pin=verify_new_demo
    original_launch=m.cmd_launch
    def launch(a):
        verify_installed_all7()
        original_launch(a)
        session=m.Session(a.out,a.port);session.assert_owned()
        session.data['new_candidate_adapter']={'source':str(Path(__file__).resolve()),'sha256':sha(__file__),'input_receipt_sha256':INPUTS_SHA,'candidate':str(candidate),'candidate_sha256':pin,'original_genuine_demo_receipts_unchanged':True,'images':0,'scope':'post-original/pre-renderer exact-target matrices only'}
        session.save()
    m.cmd_launch=launch
    original_inject=m.cmd_inject
    def inject(a):
        verify_installed_all7()
        return original_inject(a)
    m.cmd_inject=inject
    original_tick_config=m.tick_config
    def exact_config(t,h):
        require(type(h) is int and h not in (0,0xfffffffe,0xffffffff) and 0<h<=0xffffffff and h&0x7fff!=0,'Exact target fullhandle required for stable callback metadata')
        config=original_tick_config(t,h)
        require('record_pose_import' not in config and 'record_pose_ag2' not in config and 'record_pose_weapon' not in config,'Ancillary import/weapon/recipe collection forbidden')
        return config
    m.tick_config=exact_config
    original_snapshot=m.cmd_snapshot
    def snapshot(a):
        exact_config(1,a.target_handle) # reject missing/sentinel targets BEFORE even the probe arm
        require(a.already_paused,'Ordinary paused cursor required before snapshot')
        return original_snapshot(a)
    m.cmd_snapshot=snapshot
    return m

def main():
    # Preliminary parsing is inert and requires the explicit candidate even for
    # finish; the original parser still validates path/hash and session equality.
    p=argparse.ArgumentParser(add_help=False);p.add_argument('--demo',required=True);p.add_argument('--demo-sha256',required=True);a,_=p.parse_known_args()
    m=load_helper(a.demo,a.demo_sha256);args=m.build_parser().parse_args();m.validate_args(args)
    require(args.cmd in ('preflight','launch','inject','seek','snapshot','finish'),'Only passive narrow snapshots supported; preroll API omitted')
    if args.cmd=='snapshot':require(args.already_paused and args.target_handle is not None,'Snapshot requires ordinary prepositioned cursor and exact fullhandle')
    # Fresh launch remains original owned helper; finish is original graceful
    # quit with exact owner and absence-gated private configuration restoration.
    getattr(m,'cmd_'+args.cmd)(args)
if __name__=='__main__':main()
