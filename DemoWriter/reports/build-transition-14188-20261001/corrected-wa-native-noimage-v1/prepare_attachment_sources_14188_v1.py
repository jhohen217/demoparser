"""Create additive attachment reader and source-bound model-order manifest. CPU only."""
import hashlib,json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def build():
    old=HERE/'read_owned_world_14188_v2.py';assert sha(old)=='6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84'
    s=old.read_text();s=s.replace('expected_handle=None):\n    deadline','expected_handle=None,observer_control_index=298):\n    deadline')
    s=s.replace("if r['pawn']['index']==298]","if r['pawn']['index']==observer_control_index]")
    s=s.replace("'Observer API control pawn298 unavailable'","'Caller-pinned observer control pawn unavailable'")
    s=s.replace("'observer_API_control_slot':298","'observer_API_control_slot':observer_control_index")
    s=s.replace("control=owned.identity(reader,system,298,client,extent)","control=owned.identity(reader,system,args.observer_control_index,client,extent)\n            require(control['rtti']['name']=='.?AVC_CSPlayerPawn@@','Observer control is not an exact pawn')")
    s=s.replace("args.target_index,args.expected_handle)","args.target_index,args.expected_handle,args.observer_control_index)")
    s=s.replace("'owned-world-HUD-census.14188.v2'","'owned-world-HUD-census.14188.v3'")
    s=s.replace("p.add_argument('--observer-only',action='store_true')","p.add_argument('--observer-control-index',type=int,default=298);p.add_argument('--observer-only',action='store_true')")
    s=s.replace("require(type(args.target_index) is int", "require(type(args.observer_control_index) is int and 0<=args.observer_control_index<32768,'Bad observer control index')\n    require(type(args.target_index) is int")
    s=s.replace("require(len(controls)==1,'Caller-pinned observer control pawn unavailable')","require(len(controls)==1 and controls[0]['rtti']['name']=='.?AVC_CSPlayerPawn@@','Caller-pinned observer control pawn unavailable')")
    dst=HERE/'read_owned_world_14188_v3.py'
    with dst.open('x',encoding='utf-8') as f:f.write(s)
    report=ROOT/'reports/presentation-debug-20260930/current14188-shipped-skeleton-attachment-audit-v1/report.json'
    assert sha(report)=='6D29308D4C6D7509B990679A8B2FC17C2BF2F520A15E06278CDA14C56C29BE7A'
    r=json.loads(report.read_text());models=[];pins={str(report):sha(report),str(old):sha(old)}
    for m in r['body_models']+r['weapon_models']:
        dump=Path(r['extraction_directory'])/m['data_dump']['path'];assert sha(dump)==m['data_dump']['sha256'];pins[str(dump)]=sha(dump)
        t=dump.read_text();names=re.findall(r'"([^"\n]+)"',re.search(r'm_boneName\s*=\s*\[(.*?)\]',t,re.S)[1]);parents=[int(x) for x in re.findall(r'-?\d+',re.search(r'm_nParent\s*=\s*\[(.*?)\]',t,re.S)[1])]
        assert len(names)==len(parents) and len(set(names))==len(names)
        digest=hashlib.sha256(''.join(f'{i}\t{n}\t{parents[i]}\n' for i,n in enumerate(names)).encode()).hexdigest()
        groups=re.findall(r'"([^"\n]+)"',re.search(r'm_meshGroups\s*=\s*\[(.*?)\]',t,re.S)[1])
        models.append({'resource':m['resource'],'model':m['resource'].removesuffix('_c'),'names':names,'parents':parents,'bone_order_sha256':digest,'mesh_groups':groups,'attachments':m.get('attachments',{}),'weapon_metadata':m.get('weapon_metadata',{})})
    manifest={'schema':'attachment-model-orders.14188.v1','pins':pins,'models':models,'digest_grammar':'index TAB ASCII bone name TAB signed parent LF; identical current842C model_order_digest','no_native_execution':True,'gpu_visibility':'unproven'}
    with (HERE/'attachment-model-orders-14188-v1.json').open('x') as f:json.dump(manifest,f,indent=2);f.write('\n')
if __name__=='__main__':build()
