"""Create additive exporter bound to current active-slot writer and PoseV8."""
import hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest().upper()
ADDITION='''        inputs['resident_active_slot_verified']=True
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
'''
def transform(source):
    s=source.replace('import context_recipe_inputs_14188_v3 as recipes','import context_recipe_inputs_14188_v4 as recipes\nimport active_slot_csv_crosscheck_14188_v1 as active')
    s=s.replace("Path('H:/demo-restore-20260924/cache-demo-writer-target-original/release/demo-writer.exe')","ROOT/'.scratch/current-slotpool-target/release/demo-writer.exe'")
    s=s.replace('FCE2C02F6A38AC4C2D131B5F217A585DFD26D1E19BF08112B654B397D37AB1DC','9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA')
    s=s.replace('run_corrected_combined_exact_pose_14188_v6.py','run_corrected_combined_exact_pose_14188_v8.py').replace('7A4D84B7F47A6AAD7DF1957AA42E51DE628DBD05E705A6636385FFA9D9ACAE6A',sha(HERE/'run_corrected_combined_exact_pose_14188_v8.py'))
    s=s.replace('55A5DCB5CEBA8CAC6797166A8C9EDD7A91A0BC9276493FF3E5951860702463B7',sha(HERE/'context_recipe_inputs_14188_v4.py'))
    s=s.replace("DEPENDENCIES={", "DEPENDENCIES={Path(active.__file__):'"+sha(HERE/'active_slot_csv_crosscheck_14188_v1.py')+"',Path(recipes.previous_v3.__file__):'55A5DCB5CEBA8CAC6797166A8C9EDD7A91A0BC9276493FF3E5951860702463B7',",1)
    s=s.replace('pose-v6-candidate-recipe-export.v2','pose-v8-candidate-recipe-export.v3')
    marker="        ip=out/'context-recipe-inputs.json';"
    assert s.count(marker)==1;s=s.replace(marker,ADDITION+marker,1)
    return s
def main():
    with (HERE/'export_context_recipe_inputs_14188_v3.py').open('x',encoding='utf-8') as f:f.write(transform((HERE/'export_context_recipe_inputs_14188_v2.py').read_text()))
if __name__=='__main__':main()
