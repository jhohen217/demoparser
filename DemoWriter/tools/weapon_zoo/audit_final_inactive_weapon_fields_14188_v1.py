"""Bounded file-only source/final attachment and lifetime comparison."""
import hashlib,importlib.util,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'.scratch/final-inactive-weapon-fields-14188-cpu-v1'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def main():
    writer=ROOT/'.scratch/current-slotpool-target/release/demo-writer.exe';events=ROOT/'target/release/inspect-entity-events.exe'
    assert sha(writer)=='9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA' and sha(events)=='F5254DF33648EF1A362CB859C97483F88FF8F026812AF669184F82AFD18B4D8A'
    parser=ROOT/'tools/weapon_zoo/qualify_current14188_deagle_control_v3.py';spec=importlib.util.spec_from_file_location('qualified_field_text_parser',parser);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    assert sha(parser)=='653BA814C15ED6B61459D5392135C2B49A436CF7AC5011D26E0AA25A9A6B426F'
    demos=[('source',Path('D:/December24/1-000c7846-8d63-4884-9805-223186f7018d_r19.dem'),'94E1E6E920A6658D4CE88009C232E0DB86CDFC8845D40CFDA7958EA0FAB3BBDD'),('v28',ROOT/'reports/fidelity-20260930/original-december24-rebuilt-v28-secondary-bindings-20260930.dem','B8949CD3E22BE8390F706D5E03A53CC3C005DCA02C5A857E265239B82758533F'),('final',ROOT/'.scratch/final-graft-cumulative-v5-root/wF2/old-demo-engine-recipes.dem','8D2786715221E29F49DE4C7B2AD668CCA753B57EA7A71B27789CB31DAA490893')]
    assert all(sha(p)==h for _,p,h in demos);OUT.mkdir(exist_ok=False);commands=[];stages={}
    def run(label,argv):
        r=subprocess.run(argv,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180);a=OUT/(label+'.txt');b=OUT/(label+'.stderr.txt');a.write_text(r.stdout);b.write_text(r.stderr);commands.append({'argv':argv,'returncode':r.returncode,'stdout':pin(a),'stderr':pin(b)});assert r.returncode==0 and len(r.stdout)<=32*1024*1024;return r.stdout
    suffixes=['m_hOwnerEntity','m_hParent','m_hierarchyAttachName','m_vecOrigin','m_angRotation','m_bRenderEnabled','m_nBodyGroupChoices','m_nAnimationAlgorithm','m_nSecondarySkeletonMasterCount','m_iState','m_iWeaponGameplayAnimState','m_flWeaponGameplayAnimStateTime','m_nDeployTick','m_hActiveWeapon','m_hViewModel','m_hWeaponWorldModel','m_hModel']
    for label,demo,h in demos:
        result={}
        raw_events=json.loads(run(label+'-events',[str(events),str(demo)]))
        for entity in [298,816,821]:
            raw=run(f'{label}-{entity}-fields',[str(writer),'fields',str(demo),'--entity',str(entity),'--from','0','--to','1550','--raw']);writes=m.parse_field_writes(raw)
            relevant={name:rows for name,rows in writes.items() if any(s in name for s in suffixes)}
            states={}
            for tick in [2,145,146,300,1548,1549,1550]:
                at={}
                for name,rows in relevant.items():
                    prior=[(t,v) for t,v in rows if t<=tick]
                    if not prior:continue
                    latest=max(t for t,v in prior);values=sorted({v for t,v in prior if t==latest});at[name]={'last_write_tick':latest,'values':values,'ambiguous':len(values)!=1}
                states[str(tick)]=at
            result[str(entity)]={'written_fields':relevant,'latest_serialized_writes':states,'lifetime_events':[e for e in raw_events if e.get('entity')==entity and e.get('tick',-1)<=1550]}
        stages[label]=result
    provenance=ROOT/'reports/presentation-debug-20260930/live-pawn-asset-chain/inactive-molotov-hierarchy-provenance.json'
    report={'schema':'final-inactive-weapon-field-lineage-audit.14188.v1','inputs':[pin(Path(__file__)),pin(writer),pin(events),pin(parser),pin(provenance),*[pin(p) for _,p,h in demos]],'commands':commands,'stages':stages,'native_actions':False,'images':0,'acceptance':False,'limits':['Latest serialized writes do not independently establish class baseline defaults or live effective poses.','Identical checkpoint writes and same-generation bootstrap creates are retained explicitly; no native15-bit handle namespace is substituted.','Older native5440 attachment/component observations are historical evidence only; no current consumer or visibility claim.']}
    p=OUT/'report.json';p.write_text(json.dumps(report,indent=2)+'\n');print(str(p),sha(p))
if __name__=='__main__':main()
