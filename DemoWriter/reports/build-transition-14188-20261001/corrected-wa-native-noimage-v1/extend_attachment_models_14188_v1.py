"""Bounded current VPK DATA extraction for four actual inventory models. CPU only."""
import hashlib,json,re,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def main():
    proof=HERE/'current14188-presentation-assets-v1.json';assert sha(proof)=='3FC543E1CB95AD2E11FAAFED23FDA1420867C74AE768C5030248FA20AD126E0C';p=json.loads(proof.read_text())
    for k in ['vpk','vrf_cli','items_game']:assert sha(p[k]['path'])==p[k]['sha256']
    schema=Path(p['items_game']['path']).read_text();out=ROOT/'.scratch/attachment-four-inventory-models-14188-v1';out.mkdir()
    base=HERE/'attachment-model-orders-14188-v1.json';r=json.loads(base.read_text());r['schema']='attachment-model-orders.14188.v1';r['pins'].update({str(base):sha(base),str(proof):sha(proof),**{p[k]['path']:p[k]['sha256'] for k in ['vpk','vrf_cli','items_game']}})
    receipt={'schema':'attachment-inventory-model-extraction.14188.v1','pins':dict(r['pins']),'rows':[],'native_execution':False}
    paths=['weapons/models/usp_silencer/weapon_pist_usp_silencer.vmdl','weapons/models/grenade/flashbang/weapon_flashbang.vmdl','weapons/models/grenade/hegrenade/weapon_hegrenade.vmdl','weapons/models/grenade/smokegrenade/weapon_smokegrenade.vmdl']
    for index,model in enumerate(paths):
        assert re.search(r'"model_player"\s+"'+re.escape(model)+r'"',schema)
        cmd=[p['vrf_cli']['path'],'-i',p['vpk']['path'],'-f',model+'_c','-b','DATA'];result=subprocess.run(cmd,capture_output=True,text=True);dump=out/(str(index)+'-DATA.txt');dump.write_text(result.stdout);error=out/(str(index)+'-stderr.txt');error.write_text(result.stderr)
        receipt['rows'].append({'argv':cmd,'returncode':result.returncode,'stdout':str(dump),'sha256':sha(dump),'stderr':str(error),'stderr_sha256':sha(error)})
        assert result.returncode==0 and 'm_modelSkeleton' in result.stdout
        text=result.stdout;names=re.findall(r'"([^"\n]+)"',re.search(r'm_boneName\s*=\s*\[(.*?)\]',text,re.S)[1]);parents=[int(v) for v in re.findall(r'-?\d+',re.search(r'm_nParent\s*=\s*\[(.*?)\]',text,re.S)[1])];assert len(names)==len(parents) and len(set(names))==len(names) and names.count('weapon')==1
        digest=hashlib.sha256(''.join(f'{i}\t{n}\t{parents[i]}\n' for i,n in enumerate(names)).encode()).hexdigest();groups=re.findall(r'"([^"\n]+)"',re.search(r'm_meshGroups\s*=\s*\[(.*?)\]',text,re.S)[1]);r['models'].append({'resource':model+'_c','model':model,'names':names,'parents':parents,'bone_order_sha256':digest,'mesh_groups':groups,'attachments':{},'weapon_metadata':{},'semantic_holster_attachment':'unqualified; relative matrices measured for every named anchor'});r['pins'][str(dump)]=sha(dump)
    dest=out/'extraction.json';dest.write_text(json.dumps(receipt,indent=2)+'\n');r['pins'][str(dest)]=sha(dest)
    with (HERE/'attachment-model-orders-14188-v2.json').open('x') as f:json.dump(r,f,indent=2);f.write('\n')
if __name__=='__main__':main()
