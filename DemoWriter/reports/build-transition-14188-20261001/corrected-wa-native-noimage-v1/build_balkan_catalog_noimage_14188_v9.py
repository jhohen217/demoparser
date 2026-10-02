"""One additional current shipped body model, no actor/model remapping."""
import hashlib,json,re
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];DATA=ROOT/'.scratch/current14188-balkan-asset-cpu-v1/DATA.txt';EXTRACT=DATA.with_name('extraction.json')
NOIMAGE8='307EE5C79FE6734293606944C6B9672B4DC0C21780AD281CE15489DC312AB0D4'
ASSETS1='3FC543E1CB95AD2E11FAAFED23FDA1420867C74AE768C5030248FA20AD126E0C'
AUDITOR1='BFFD4E1CCCD36B8CF9F71B61F31172C4142D9F7B71327635C92E55C539DD31AF'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def array(t,key):
    rows=re.findall(r'\b'+key+r'\s*=\s*\[([^\]]*)\]',t,re.S);assert len(rows)==1,key;return rows[0]
def create(p,contents):
    with p.open('x',encoding='utf-8') as f:f.write(contents)
def transform_noimage(source,auditor_sha):
    s=source.replace('audit_native_presentation_14188_v1.py','audit_native_presentation_14188_v2.py').replace(AUDITOR1,auditor_sha).replace('corrected-combined-noimage-native-plan.14188.v8','corrected-combined-noimage-native-plan.14188.v9').replace('corrected-combined-noimage-run.14188.v8','corrected-combined-noimage-run.14188.v9')
    marker='    parent_v7=HERE/'
    s=s.replace(marker,"    parent_v8=HERE/'run_corrected_combined_noimage_14188_v8.py'\n    require(sha(parent_v8)=='"+NOIMAGE8+"','Frozen V8 lineage changed')\n"+marker,1)
    s=s.replace('    pins[str(parent_v7)]=sha(parent_v7)','    pins[str(parent_v7)]=sha(parent_v7)\n    pins[str(parent_v8)]=sha(parent_v8)',1)
    s=s.replace("'first_load_resume':True,'startup_settle_seconds'","'third_body_model_current_asset_admitted':True,'preserved_v8_source_sha256':'"+NOIMAGE8+"','first_load_resume':True,'startup_settle_seconds'",1)
    return s
def main():
    old=HERE/'current14188-presentation-assets-v1.json';assert sha(old)==ASSETS1;catalog=json.loads(old.read_text());ex=json.loads(EXTRACT.read_text())
    assert ex['inputs']['vpk']==catalog['vpk'] and ex['inputs']['vrf_cli']==catalog['vrf_cli']
    for p in ex['inputs'].values():assert sha(p['path'])==p['sha256']
    for r in ex['commands']:
        assert r['returncode']==0 and all(sha(r[k]['path'])==r[k]['sha256'] for k in ['stdout','stderr'])
    text=DATA.read_text();names=re.findall(r'"([^"\n]+)"',array(text,'m_boneName'));parents=list(map(int,re.findall(r'-?\d+',array(text,'m_nParent'))));assert len(names)==len(parents)==86 and len(set(names))==86
    model=re.findall(r'^\s*m_name\s*=\s*"([^"]+)"',text,re.M)[0];assert model=='agents/models/tm_balkan/tm_balkan_variantg.vmdl'
    groups=re.findall(r'"([^"\n]+)"',array(text,'m_meshGroups'));third=sum(1<<i for i,n in enumerate(groups) if '#&thirdperson_' in n);first=sum(1<<i for i,n in enumerate(groups) if '#&firstperson_' in n);assert third==3 and first==12
    catalog['schema']='current14188-presentation-assets.v2';catalog['previous_catalog']=pin(old);catalog['balkan_extraction']=pin(EXTRACT);catalog['body_models'][model]={'mesh_groups':groups,'thirdperson_group_bits':third,'firstperson_group_bits':first,'ref_mesh_group_masks':list(map(int,re.findall(r'\d+',array(text,'m_refMeshGroupMasks')))),'compiled_DATA':pin(DATA),'bone_count':86,'bone_order_sha256':hashlib.sha256(''.join(f'{i}\t{n}\t{parents[i]}\n' for i,n in enumerate(names)).encode()).hexdigest(),'bone_names':names,'bone_parents':parents,'no_model_remap':True}
    new=HERE/'current14188-presentation-assets-v2.json';create(new,json.dumps(catalog,indent=2)+'\n')
    old=HERE/'audit_native_presentation_14188_v1.py';assert sha(old)==AUDITOR1;s=old.read_text().replace('current14188-presentation-assets-v1.json','current14188-presentation-assets-v2.json').replace(ASSETS1,sha(new)).replace('native-presentation-prerequisites.14188.v1','native-presentation-prerequisites.14188.v2')
    s=s.replace("rows += [x['compiled_DATA'] for x in a['body_models'].values()]","rows += [a['previous_catalog'],a['balkan_extraction']]\n    extra=json.loads(Path(a['balkan_extraction']['path']).read_text())\n    rows += [r[k] for r in extra['commands'] for k in ('stdout','stderr')]\n    rows += [x['compiled_DATA'] for x in a['body_models'].values()]",1)
    auditor=HERE/'audit_native_presentation_14188_v2.py';create(auditor,s)
    old=HERE/'run_corrected_combined_noimage_14188_v8.py';assert sha(old)==NOIMAGE8;create(HERE/'run_corrected_combined_noimage_14188_v9.py',transform_noimage(old.read_text(),sha(auditor)))
    old=HERE/'attachment-model-orders-14188-v2.json';manifest=json.loads(old.read_text());manifest['pins'].update({str(new):sha(new),str(DATA):sha(DATA),str(EXTRACT):sha(EXTRACT),str(old):sha(old)})
    for r in ex['commands']:
        for k in ('stdout','stderr'):manifest['pins'][r[k]['path']]=r[k]['sha256']
    manifest['models'].append({'resource':model+'_c','model':model,'names':names,'parents':parents,'bone_order_sha256':catalog['body_models'][model]['bone_order_sha256'],'mesh_groups':groups,'attachments':{},'weapon_metadata':{},'no_model_remap':True})
    create(HERE/'attachment-model-orders-14188-v3.json',json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({'balkan_model':model,'thirdperson_bits':third,'firstperson_bits':first,'bones':86,'bone_order_digest':catalog['body_models'][model]['bone_order_sha256'],'noimage9':pin(HERE/'run_corrected_combined_noimage_14188_v9.py'),'auditor2':pin(auditor),'catalog2':pin(new)},indent=2))
if __name__=='__main__':main()
