"""Resolve the actual closed control model against current shipped VPK; no native."""
import hashlib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'tools'))
from source2_resource_id import resource_id
OUT=ROOT/'.scratch/current14188-deagle-control-body-model-cpu-v1'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def main():
    vpk=Path('C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo/pak01_dir.vpk');cli=Path('B:/kajiya-main/docs/ValveResourceFormat/CLI/bin/Debug/Source2Viewer-CLI.exe')
    assert sha(vpk)=='FAC8FF988AB9A20C3175C33FD4C5196DA3798A0DDCEA9FE0A5565AB33CFFB5A9' and sha(cli)=='B251613984061163A905E736C0D8C1FBF97454FA64B703FFFB1920A45BCC9CF3'
    fields=ROOT/'.scratch/current14188-deagle-control-qualified-v3/raw/pawn-421-all-fields.txt';text=fields.read_text();values=re.findall(r'CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_hModel\s+U64\((\d+)\)',text);assert values and {int(x) for x in values}=={17943531955882282213}
    assert resource_id('agents/models/tm_phoenix/tm_phoenix.vmdl')==14379379687539722497
    OUT.mkdir(exist_ok=False);commands=[]
    def run(label,argv):
        r=subprocess.run(argv,capture_output=True,timeout=120);a=OUT/(label+'.txt');b=OUT/(label+'.stderr.txt');a.write_bytes(r.stdout);b.write_bytes(r.stderr);commands.append({'argv':argv,'returncode':r.returncode,'stdout':pin(a),'stderr':pin(b)});assert r.returncode==0 and len(r.stdout)<=64*1024*1024;return r.stdout.decode('utf-8',errors='replace')
    listing=run('vpk-model-list',[str(cli),'-i',str(vpk),'--vpk_list'])
    models=[(m[1][:-2],int(m[2])) for line in listing.splitlines() if (m:=re.fullmatch(r'(\S+\.vmdl_c) CRC:\S+ size:(\d+)\s*',line))]
    matches=[{'model':p,'bytes':n,'resource_id':resource_id(p)} for p,n in models if resource_id(p)==17943531955882282213];assert len(matches)==1
    data=run('actual-model-DATA',[str(cli),'-i',str(vpk),'-f',matches[0]['model']+'_c','-b','DATA'])
    run('actual-model-RERL',[str(cli),'-i',str(vpk),'-f',matches[0]['model']+'_c','-b','RERL'])
    def array(k):
        rows=re.findall(r'\b'+k+r'\s*=\s*\[([^\]]*)\]',data,re.S);assert len(rows)==1;return rows[0]
    names=re.findall(r'"([^"\n]+)"',array('m_boneName'));parents=list(map(int,re.findall(r'-?\d+',array('m_nParent'))));assert len(names)==len(parents)==len(set(names))
    digest=hashlib.sha256(''.join(f'{i}\t{n}\t{parents[i]}\n' for i,n in enumerate(names)).encode()).hexdigest()
    catalog=ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/attachment-model-orders-14188-v4.json';phoenix=next(x for x in json.loads(catalog.read_text())['models'] if x['model']=='agents/models/tm_phoenix/tm_phoenix.vmdl')
    result={'schema':'deagle-control-current-body-resource-audit.14188.v1','inputs':[pin(Path(__file__)),pin(ROOT/'tools/source2_resource_id.py'),pin(fields),pin(vpk),pin(cli),pin(catalog)],'commands':commands,'vpk_models_checked':len(models),'actual_model':{**matches[0],'names':names,'parents':parents,'bone_order_sha256':digest},'candidate_model':phoenix['model'],'exact_model_equal':matches[0]['model']==phoenix['model'],'exact_bone_name_parent_order_equal':names==phoenix['names'] and parents==phoenix['parents'],'differing_name_indices':[i for i,(a,b) in enumerate(zip(names,phoenix['names'])) if a!=b],'native_actions':False,'images':0,'physical_calibration_admitted':False,'limit':'A matching skeleton order alone is not equal body geometry/attachments or physical control admission.'}
    p=OUT/'report.json';p.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({'report':pin(p),'actual_model':matches[0],'exact_order':result['exact_bone_name_parent_order_equal'],'different_indices':len(result['differing_name_indices'])}))
if __name__=='__main__':main()
