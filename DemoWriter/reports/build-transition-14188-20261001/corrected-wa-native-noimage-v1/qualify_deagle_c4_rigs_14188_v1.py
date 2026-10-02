"""Current item-schema-selected rigs; bounded DATA/RERL, no native/images."""
import hashlib,json,re,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];OUT=ROOT/'.scratch/current14188-deagle-c4-rigs-cpu-v1'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def main():
    old=HERE/'attachment-model-orders-14188-v3.json';manifest=json.loads(old.read_text());catalog=json.loads((HERE/'current14188-presentation-assets-v2.json').read_text());items=Path(catalog['items_game']['path']);assert sha(items)==catalog['items_game']['sha256'];text=items.read_text()
    tokens=[m[0] for m in re.finditer(r'//[^\n]*|"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+',text) if not m[0].startswith('//')];pos=0
    def value(t):return t[1:-1] if t.startswith('"') else t
    def parse(stop=False):
        nonlocal pos
        rows=[]
        while pos<len(tokens):
            if tokens[pos]=='}':assert stop;pos+=1;return rows
            key,t=tokens[pos:pos+2];pos+=2;rows.append((value(key),parse(True) if t=='{' else value(t)))
        assert not stop;return rows
    game=next(v for k,v in parse() if k=='items_game')
    def block(section,key):
        rows=[v for k,s in game if k==section for n,v in s if n==str(key)];assert len(rows)==1;return rows[0]
    def field(rows,key):
        vals=[v for k,v in rows if k==key];assert len(vals)==1;return vals[0]
    OUT.mkdir();models=[];commands=[]
    for item in [1,49]:
        definition=block('items',item);prefab=field(definition,'prefab');base=block('prefabs',prefab);selected=definition if any(k=='model_player' for k,v in definition) else base
        model=field(selected,'model_player');assert model==field(selected,'model_world');resource=model+'_c'
        assert sha(catalog['vpk']['path'])==catalog['vpk']['sha256'] and sha(catalog['vrf_cli']['path'])==catalog['vrf_cli']['sha256']
        for part in ['DATA','RERL']:
            argv=[catalog['vrf_cli']['path'],'-i',catalog['vpk']['path'],'-f',resource,'-b',part];r=subprocess.run(argv,capture_output=True);output=OUT/f'item{item}-{part}.txt';stderr=OUT/f'item{item}-{part}.stderr.txt';output.write_bytes(r.stdout);stderr.write_bytes(r.stderr);commands.append({'argv':argv,'returncode':r.returncode,'stdout':pin(output),'stderr':pin(stderr)});assert r.returncode==0
        dump=OUT/f'item{item}-DATA.txt';t=dump.read_text();assert re.findall(r'^\s*m_name\s*=\s*"([^"]+)"',t,re.M)[0]==model
        def array(k):
            rows=re.findall(r'\b'+k+r'\s*=\s*\[([^\]]*)\]',t,re.S);assert len(rows)==1;return rows[0]
        names=re.findall(r'"([^"\n]+)"',array('m_boneName'));parents=list(map(int,re.findall(r'-?\d+',array('m_nParent'))));assert len(names)==len(parents) and len(names)==len(set(names)) and names.count('weapon')==1
        groups=re.findall(r'"([^"\n]+)"',array('m_meshGroups'));digest=hashlib.sha256(''.join(f'{i}\t{n}\t{parents[i]}\n' for i,n in enumerate(names)).encode()).hexdigest()
        rows={'resource':resource,'model':model,'names':names,'parents':parents,'bone_order_sha256':digest,'mesh_groups':groups,'attachments':{},'weapon_metadata':{'current_item':item,'designer':field(definition,'name'),'item_class':field(base,'item_class'),'prefab':prefab,'model_source':'exact current items_game item/prefab selection'},'compiled_DATA':pin(dump)};models.append(rows);manifest['models'].append(rows)
    proof={'schema':'current14188-deagle-c4-rig-proof.v1','inputs':[pin(items),catalog['vpk'],catalog['vrf_cli'],pin(old),pin(Path(__file__))],'commands':commands,'models':models,'no_native':True,'no_images':True,'GPU_visibility':'unproven'};p=OUT/'proof.json';p.write_text(json.dumps(proof,indent=2)+'\n');manifest['pins'].update({str(p):sha(p),str(old):sha(old),str(items):sha(items),catalog['vpk']['path']:catalog['vpk']['sha256'],catalog['vrf_cli']['path']:catalog['vrf_cli']['sha256'],str(Path(__file__)):sha(Path(__file__))})
    for r in commands:
        for k in ['stdout','stderr']:manifest['pins'][r[k]['path']]=r[k]['sha256']
    with (HERE/'attachment-model-orders-14188-v4.json').open('x') as f:json.dump(manifest,f,indent=2);f.write('\n')
    print(json.dumps({'proof':pin(p),'manifest':pin(HERE/'attachment-model-orders-14188-v4.json'),'models':[(r['model'],len(r['names']),r['bone_order_sha256']) for r in models]},indent=2))
if __name__=='__main__':main()
