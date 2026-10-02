"""CPU-only create-new candidate exports and PoseV6 source-wire14 manifests.

Never launches CS2/HLAE, prepares a native plan, or changes recipe/demo bytes.
Failures retain raw stdout/stderr/CSV/events and an explicit failed receipt.
"""
import argparse,csv,hashlib,json,re,subprocess,sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE))
import context_recipe_inputs_14188_v4 as recipes
import active_slot_csv_crosscheck_14188_v1 as active
ROOT=HERE.parents[2]
WRITER=ROOT/'.scratch/current-slotpool-target/release/demo-writer.exe'
INSPECTOR=Path('H:/demo-restore-20260924/cache-demo-writer-target-original/release/inspect-entity-events.exe')
WRITER_SHA='9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA'
INSPECTOR_SHA='F5254DF33648EF1A362CB859C97483F88FF8F026812AF669184F82AFD18B4D8A'
POSE=HERE/'run_corrected_combined_exact_pose_14188_v8.py'
POSE_SHA='74D3D8002ADE6C984D5890E79E6DE5AB8FE2B83CF883CFF4B378A045007EC81B'
MAX_CSV=64*1024*1024;MAX_EVENTS=16*1024*1024
BOOTSTRAP_PROOF=HERE.parent/'v28-bootstrap-create-proof-cpu-v1/receipt.json'
BOOTSTRAP_SHA='66B134723F14E6E978B4D8335DAFCBB9A0BCD15E77BC7A0DC375240A1E462181'
BASE_SHA='B8949CD3E22BE8390F706D5E03A53CC3C005DCA02C5A857E265239B82758533F'
DEPENDENCIES={Path(active.__file__):'FAED13229ED1ACFC27A234A985B4F8897D3C01B338F66847E85BCC2B87F5278E',Path(recipes.previous_v3.__file__):'55A5DCB5CEBA8CAC6797166A8C9EDD7A91A0BC9276493FF3E5951860702463B7',Path(recipes.__file__):'A6263327D978EA9A73A023C418C294C8E4B0455129237B69930D6004F05A3775',Path(recipes.wire.__file__):'A91D44FACD3AF70853B3B133A0AE7EBBE8CF5E9CAA1E767112BE48518CC39AF2',Path(recipes.previous.__file__):'8704FA0CCE674772B0E3D72CD3BB22BA2DF50A811BAB69046ECB4CA27C381EB3',Path(recipes.previous.old.__file__):'A87B977E54AAF8B154E4EA1378E8916F5094FB1BD21DE6E950407E7047B70B02',Path(recipes.matcher.__file__):'648398DEF9CDD43AD3419A7D1A062DAA21691E8DE3974729BA364FF517723169'}

def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest().upper()
def pin(p):p=Path(p).resolve();return {'path':str(p),'sha256':sha(p),'bytes':p.stat().st_size}
def require(ok,message):
    if not ok:raise ValueError(message)
def write(p,obj):
    with Path(p).open('x',encoding='utf-8') as f:f.write(json.dumps(obj,indent=2)+'\n')
def safe_path(p,root,absent=False):
    p=Path(p).absolute();require(p.is_relative_to(root),'Path outside allowed C workspace')
    require(all(not x.exists() or (not x.is_symlink() and not x.stat().st_file_attributes&0x400) for x in [p,*p.parents]),'Reparse path rejected')
    if absent:require(not p.exists() and p.parent.is_dir(),'Create-new output required with existing parent')
    return p

def candidate_generations(events,identities):
    require(type(events) is list and all(type(e) is dict for e in events),'Malformed candidate event export')
    require(sha(BOOTSTRAP_PROOF)==BOOTSTRAP_SHA,'Pinned V28 bootstrap proof changed')
    baseline=json.loads(BOOTSTRAP_PROOF.read_text())
    require(baseline['base']['sha256']==BASE_SHA and sha(baseline['base']['path'])==BASE_SHA and baseline['inspector_sha256']==INSPECTOR_SHA and baseline['inspector']==str(INSPECTOR).replace('\\','/') and baseline['returncode']==0,'V28 bootstrap export provenance differs')
    require(sha(baseline['events']['path'])==baseline['events']['sha256'],'V28 bootstrap raw events changed')
    retained=[e for e in events if e.get('entity') in (143,298) and e.get('kind') in ('create','delete')]
    require(retained==baseline['selected_records_in_export_order'],'Candidate bootstrap generation/class/checkpoint/order differs from pinned V28')
    measured={}
    for key,declared in identities.items():
        index=int(key);creates=[e for e in retained if e['entity']==index]
        require(creates and all(e['kind']=='create' and e['serial']==declared['source_serial'] and e['class_name']=='CCSPlayerPawn' for e in creates),'Candidate actor generation missing/changed/reused')
        ordinary=[e for e in creates if e['checkpoint'] is False]
        require([e['tick'] for e in ordinary]==[0,1],'Only exact V28 ordinary bootstrap0/1 admitted')
        measured[key]={'source_namespace':'source_demo_wire14','source_entity':index,'source_serial':declared['source_serial'],'source_full_handle':declared['source_full_handle'],'ordinary_creates':ordinary,'checkpoint_creates':[e for e in creates if e['checkpoint'] is True],'delete_count':0,'bootstrap_genealogy':'exact pinned V28 converted0/1 same-generation bootstrap plus preserved checkpoints'}
    return measured

def export(candidate,candidate_sha,out):
    candidate=safe_path(candidate,ROOT);out=safe_path(out,ROOT,True)
    require(candidate.suffix.lower()=='.dem' and candidate.is_file() and re.fullmatch('[0-9A-Fa-f]{64}',candidate_sha or '') and sha(candidate)==candidate_sha.upper(),'Explicit candidate DEM SHA differs')
    require(sha(WRITER)==WRITER_SHA and sha(INSPECTOR)==INSPECTOR_SHA and sha(POSE)==POSE_SHA,'Pinned exporter/inspector/PoseV6 changed')
    require(all(sha(p)==h for p,h in DEPENDENCIES.items()),'Pinned input reader dependency changed')
    proof=json.loads(recipes.wire.PROOF.read_text());absence=json.loads(recipes.previous.ABSENCE_PROOF.read_text());out.mkdir()
    receipt={'schema':'pose-v8-candidate-recipe-export.v3','candidate':pin(candidate),'writer':pin(WRITER),'inspector':pin(INSPECTOR),'helper':pin(Path(__file__)),'dependencies':[pin(p) for p in DEPENDENCIES],'native_launched':False,'native_plan_prepared':False,'acceptance':False,'complete':False,'commands':[]}
    def run(argv,label,destination=None):
        require(sha(candidate)==candidate_sha.upper(),'Candidate changed before export')
        r=subprocess.run(argv,capture_output=True);stdout=out/(label+'.stdout.log');stderr=out/(label+'.stderr.log');stdout.write_bytes(r.stdout);stderr.write_bytes(r.stderr)
        receipt['commands'].append({'argv':argv,'returncode':r.returncode,'stdout':pin(stdout),'stderr':pin(stderr)})
        if destination is not None:Path(destination).write_bytes(r.stdout)
        require(r.returncode==0,'CPU exporter failed: '+label);require(sha(candidate)==candidate_sha.upper(),'Candidate changed during export');return r
    try:
        events=out/'candidate-entity-events.json';run([str(INSPECTOR),str(candidate)],'candidate-events',events);require(events.stat().st_size<=MAX_EVENTS,'Candidate event output exceeds bound')
        generations=candidate_generations(json.loads(events.read_text()),proof['identities']);generation_proof=out/'candidate-generation-proof.json';write(generation_proof,{'schema':'candidate-source-wire14-generations.v1','candidate':pin(candidate),'inspector':pin(INSPECTOR),'events':pin(events),'invocation':receipt['commands'][0],'original_identity_proof':pin(recipes.wire.PROOF),'v28_bootstrap_proof':pin(BOOTSTRAP_PROOF),'identities':generations,'native_launched':False});receipt['candidate_generations']=pin(generation_proof)
        inputs={'schema':'context-recipe-inputs.14188.v3','candidate':str(candidate),'candidate_sha256':candidate_sha.upper(),'actors':{}}
        for key,declared in proof['identities'].items():
            index=int(key);fields={'source_namespace':'source_demo_wire14','source_index_bits':14,'source_entity':index,'source_serial':declared['source_serial'],'source_full_handle':declared['source_full_handle'],'source_identity_proof':str(recipes.wire.PROOF),'source_identity_proof_sha256':recipes.wire.PROOF_SHA}
            recipes.wire.identity(fields,index)
            cp=out/f'pawn{index}-candidate-pose.csv';mp=out/f'pawn{index}-candidate-provenance.json';argv=[str(WRITER),'pose',str(candidate),'--entity',str(index),'--from','0','--to','10000000','--output',str(cp)];run(argv,f'pawn{index}-pose');require(cp.is_file() and cp.stat().st_size<=MAX_CSV,'Candidate CSV absent/unbounded')
            with cp.open(encoding='utf-8-sig',newline='') as f:
                reader=csv.DictReader(f);require(reader.fieldnames and len(reader.fieldnames)==len(set(reader.fieldnames)),'Missing/duplicate CSV columns');ix,ticks=recipes.matcher.csv_index(reader)
            sources=[cp,candidate,WRITER,INSPECTOR,events,generation_proof,recipes.wire.PROOF,BOOTSTRAP_PROOF,Path(__file__),out/f'pawn{index}-pose.stdout.log',out/f'pawn{index}-pose.stderr.log',*DEPENDENCIES]
            manifest={'schema':'numeric-source-wire14-recipe-csv-provenance.v1',**fields,'sources':[pin(p) for p in sources],'csv_origin':{'command':argv},'declared_export_interval':[0,10000000],'rows':len(ticks),'actual_csv_tick_range':[ticks[0],ticks[-1]],'candidate_generation_proof':pin(generation_proof)};write(mp,manifest)
            original=next(x for x in absence['exports'] if x['actor']==index)
            inputs['actors'][key]={'candidate_source_graft':{**fields,'namespace':'serialized_AG2','csv':str(cp),'csv_sha256':sha(cp),'manifest':str(mp),'manifest_sha256':sha(mp)},'original_source':{**fields,'namespace':'absent_original_AG2','csv':original['csv'],'csv_sha256':original['sha256'],'absence_proof':str(recipes.previous.ABSENCE_PROOF),'absence_proof_sha256':recipes.previous.ABSENCE_SHA}}
        inputs['resident_active_slot_verified']=True
        for key,labels in inputs['actors'].items():
            index=int(key);row=labels['candidate_source_graft'];histories={};raw={}
            for name,field in [('topology','m_topology'),('active_slot','m_nSerializePoseRecipeAG2ActiveSlot'),('vector_lengths','<vector length>')]:
                argv=[str(WRITER),'fields',str(candidate),'--entity',str(index),'--from','0','--to','10000000','--only',field,'--raw']
                result=run(argv,f'pawn{index}-resident-{name}');inv=receipt['commands'][-1]
                require(len(result.stdout)<=MAX_CSV,'Resident field history exceeds bound')
                histories[name]=result.stdout.decode('utf-8-sig');raw[name]=inv
            checked=active.crosscheck(row['csv'],histories)
            pp=out/f'pawn{index}-resident-active-slot-proof.json'
            resident={'schema':'active-slot-csv-provenance.14188.v1','candidate':str(candidate),'candidate_sha256':candidate_sha.upper(),'writer':pin(WRITER),'csv':pin(row['csv']),'entity':index,'declared_interval':[0,10000000],'histories':raw,'check':checked,'inputs':[pin(p) for p in [candidate,WRITER,Path(row['csv']),Path(active.__file__),Path(__file__)]]}
            write(pp,resident);row['active_slot_proof']=str(pp);row['active_slot_proof_sha256']=sha(pp)
        ip=out/'context-recipe-inputs.json';write(ip,inputs);_,_,pins=recipes.admit(ip,candidate,candidate_sha);receipt.update(complete=True,recipe_inputs=pin(ip),validated_pins=pins,limits=['CPU input export only; no native playback or final acceptance.','Independent original and candidate source generations; no native handle equality or consumer semantic acceptance.'])
    except BaseException as ex:
        receipt['failure']={'type':type(ex).__name__,'message':str(ex)};raise
    finally:write(out/'export-receipt.json',receipt)
    return receipt

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--candidate-sha256',required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();r=export(a.candidate,a.candidate_sha256,a.out);print(json.dumps({'complete':r['complete'],'recipe_inputs':r['recipe_inputs'],'native_launched':False}))
if __name__=='__main__':main()
