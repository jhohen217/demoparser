"""Export explicit, bounded AWP resident queries for donor/base/final 153-frame join."""
from __future__ import annotations
import argparse, hashlib, json, subprocess
from pathlib import Path

ROOT=Path(r'C:\demoparser\DemoWriter')
STREAM=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wB/pawn326-slot-stream.json'
DONOR=ROOT/'.scratch/wb326-inventory-v10-run-root/run-0d616164a9/ag2replay_0d616164a9.dem'
BASE=ROOT/'.scratch/wA-current-slotpool-regraft-20261001/graft/old-demo-engine-recipes.dem'
FINAL=ROOT/'.scratch/final-graft-cumulative-v6-wb326-v10/wF2/old-demo-engine-recipes.dem'
AUDIT=ROOT/'target/release/audit-entity-fields.exe'
WRITER=ROOT/'target/release/demo-writer.exe'
EXPECTED={'slotstream':'B7BA1019F493418212425F4E0D6F6036CF7A6371F7E82A02DB6C3C4C1F70984C',
          'donor':'B3FE51667E28B0747EE302D577C9EF8EC4B2537CFFBE26489F62D654DDAAB5EA',
          'base':'804EC78193D00B60D9DF49AFB769F23C37209DDEF25105C9054443DCA89329C2',
          'final':'198F381A900A9A14AFE2822AB746A4F6462434D15960EC080D5406CC78A820B6'}

def sha(p:Path)->str:
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest().upper()

def pin(p:Path): return {'path':str(p.resolve()),'sha256':sha(p),'bytes':p.stat().st_size}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path,default=ROOT/'.scratch/awp-sequence-model-v3-query-run')
    args=ap.parse_args()
    stream=json.loads(STREAM.read_text(encoding='utf-8-sig'))
    frames=stream['frames']
    if len(frames)!=153 or frames[0]['target_tick']!=1549 or frames[-1]['target_tick']!=1701 or frames[0]['source_tick']!=6988 or frames[-1]['source_tick']!=7140:
        raise ValueError('slotstream is not the exact 1549..1701 / 6988..7140 mapping')
    demos={'donor':DONOR,'base':BASE,'final':FINAL}
    for k,p in [('slotstream',STREAM),*demos.items()]:
        if sha(p)!=EXPECTED[k]: raise ValueError(f'{k} input hash differs from frozen input')
    if args.out.exists(): raise FileExistsError(f'output directory already exists: {args.out}')
    args.out.mkdir(parents=True,exist_ok=False)
    audit_meta={}
    for name,demo in demos.items():
        donor=name=='donor'
        weapon=(493,189,116) if donor else (574,184,483)
        pawn=(165,45,87) if donor else (326,41,689)
        ticks=[f['source_tick'] if donor else f['target_tick'] for f in frames]
        weapon_paths=[[4,16]] if name!='final' else [[2],[4,9],[4,10],[4,16],[10],[80]]
        pawn_paths=[[87,1]] if donor else [[88,1]]
        queries=[]
        for tick in ticks:
            queries.append({'tick':tick,'entity_id':weapon[0],'class_id':weapon[1],'serial':weapon[2],'field_paths':weapon_paths})
            if name=='final': queries.append({'tick':tick,'entity_id':pawn[0],'class_id':pawn[1],'serial':pawn[2],'field_paths':pawn_paths})
        qpath=args.out/f'{name}-queries.json'; apath=args.out/f'{name}-audit.json'
        qpath.write_text(json.dumps({'queries':queries},separators=(',',':'))+'\n',encoding='utf-8')
        run=subprocess.run([str(AUDIT),str(demo),str(qpath)],capture_output=True,text=True)
        if run.returncode: raise RuntimeError(f'{name} audit failed ({run.returncode}): {run.stderr[-2000:]}')
        apath.write_text(run.stdout,encoding='utf-8')
        audit_meta[name]={'demo':pin(demo),'queries':pin(qpath),'audit':pin(apath),'query_count':len(queries)}
    netpath=args.out/'final-netticks.csv'
    run=subprocess.run([str(WRITER),'net-ticks',str(FINAL)],capture_output=True,text=True)
    if run.returncode: raise RuntimeError(f'final net-ticks export failed ({run.returncode}): {run.stderr[-2000:]}')
    netpath.write_text(run.stdout,encoding='utf-8')
    receipt={'schema':'awp-mhmodel-query-export-v3','scope':'Explicit [4,16] m_hModel path for exactly 153 donor/base/final AWP rows; final also carries V2 fields and pawn active handle. Read-only exports; no DEM writes.',
        'frames':153,'target_ticks':[1549,1701],'donor_capture_ticks':[6988,7140],
        'model_field':{'name':'CBodyComponentBaseAnimGraph.m_hModel','path':[4,16],'wire_type':'U64'},
        'inputs':{'slotstream':pin(STREAM),'audit_exe':pin(AUDIT),'writer':pin(WRITER)},
        'exports':audit_meta,'final_net_ticks':pin(netpath)}
    rpath=args.out/'query-export-receipt.json'; rpath.write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'out':str(args.out.resolve()),'receipt':pin(rpath),'exports':audit_meta,'final_net_ticks':pin(netpath)}))

if __name__=='__main__': main()
