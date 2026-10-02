"""File-only exact live-generation scalar resident export for final old298 weapons."""
import hashlib, json, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'.scratch/final-inactive-attachment-resident-14188-cpu-v1'
def pin(p): return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    ancestor=ROOT/'.scratch/final-inactive-weapon-fields-14188-cpu-v1/report.json'
    assert pin(ancestor)['sha256']=='071293D0FB3FD25869402DFBFD1165B67145BB97BF8794FEBE0F5AF1FC5D8EFC'
    a=json.loads(ancestor.read_text());demo=Path(a['inputs'][-1]['path']);tool=ROOT/'target/release/audit-entity-fields.exe'
    assert pin(demo)['sha256']=='8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893'
    assert pin(tool)['sha256']=='ABEE96D30B8B5E4555ACD2F20F5F7E3FCB28E63DB20B66190BBF2B1C0DF300BB'
    queries=[]
    for ent,v in a['stages']['final'].items():
        for tick in [146,300]:
            e=max((e for e in v['lifetime_events'] if e['kind']=='create' and e['tick']<=tick),key=lambda e:e['tick'])
            assert not any(x['kind']=='delete' and e['tick']<x['tick']<=tick for x in v['lifetime_events'])
            queries.append({'tick':tick,'entity_id':int(ent),'class_id':e['class_id'],'serial':e['serial'],'field_paths':[]})
    OUT.mkdir(exist_ok=False);q=OUT/'queries.json';q.write_text(json.dumps({'queries':queries},indent=2)+'\n')
    argv=[str(tool),str(demo),str(q)];r=subprocess.run(argv,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
    raw=OUT/'resident-raw.json';err=OUT/'resident.stderr.txt';raw.write_text(r.stdout);err.write_text(r.stderr);assert r.returncode==0
    rows=json.loads(r.stdout)
    assert {(x['tick'],x['entity_id'],x['class_id'],x['serial']) for x in rows}=={(x['tick'],x['entity_id'],x['class_id'],x['serial']) for x in queries}
    names=['m_hOwnerEntity','m_hParent','m_hierarchyAttachName','m_nParentAttachment','m_iState','m_hActiveWeapon','m_nAnimationAlgorithm','m_nSecondarySkeletonMasterCount','m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimState','m_nDeployTick']
    selected=[x for x in rows if any(n in x['field_name'] for n in names)]
    report={'schema':'final-inactive-attachment-resident-audit.14188.v1','inputs':[pin(Path(__file__)),pin(ancestor),pin(tool),pin(demo),pin(q),pin(raw),pin(err)],'argv':argv,'returncode':r.returncode,'rows':selected,'native_actions':False,'acceptance':False,'limits':['Resident recorded scalar fields include class baseline and packet updates, but do not establish live native cached holster data or final physical poses.','m_nParentAttachmentOrBone is client-derived and may not exist in the network serializer; missing output is not zero.','Exact generation existence required for each target tick; no stale fields after deletion are admitted.']}
    p=OUT/'report.json';p.write_text(json.dumps(report,indent=2)+'\n');print(p,pin(p)['sha256'])
if __name__=='__main__':main()
