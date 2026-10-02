import hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];HERE=Path(__file__).resolve().parent
OUT=ROOT/'reports/build-transition-14188-20261001/legacy-viewmodel-owned-sampler-v1-cpu-review'
def pin(p):return {'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest().upper()}
def main():
    OUT.mkdir();test=HERE/'test_read_legacy_viewmodel_slots_14188_v1.py';r=subprocess.run([sys.executable,str(test)],capture_output=True,text=True)
    for name,value in [('stdout.txt',r.stdout),('stderr.txt',r.stderr)]:
        with (OUT/name).open('x',encoding='utf-8') as f:f.write(value)
    assert r.returncode==0
    image=ROOT/'reports/build-transition-14188-20261001/inputs/client_9ddf30d68b8ef666.dll';b=image.read_bytes()
    assert hashlib.sha256(b).hexdigest().upper()=='9DDF30D68B8EF66607783D418C4F74A6004CF2104572E6C630625E52C1C1202D'
    names={n:b.count(n.encode()) for n in ('C_BaseViewModel','C_CSGOViewModel','C_PredictedViewModel')};assert not any(names.values())
    report={'schema':'legacy-viewmodel-owned-sampler-v1-cpu-review.v1','test_count':5,'CPU_tests_passed':True,'native_execution_performed':False,'acceptance':False,
        'inputs':[pin(p) for p in [HERE/'read_legacy_viewmodel_slots_14188_v1.py',test,Path(__file__),image,OUT/'stdout.txt',OUT/'stderr.txt']],
        'current_image_legacy_type_literal_counts':names,'scope':'Exact final candidate source legacy indices/serialized generations retained independently of current native15 identities. Two owned memory passes of source slots and all current view/HUD classes; cap64; exact runtime RTTI base-model ancestry required before current base scene/render/owner fields. Mutable raw compare is reported, never silently normalized.',
        'limits':['Public tick label requires caller fresh exact demo_marktick before/after; sampler native clock is distinct.','Source slots can be empty/reused; absent current legacy class cannot justify stale weapon-handle offsets.','Legacy weapon-handle field and bones explicitly unmeasured.','Scene/component enabled bits do not prove submitted draw or visible pixels.']}
    with (OUT/'review.json').open('x',encoding='utf-8') as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps(pin(OUT/'review.json')))
if __name__=='__main__':main()
