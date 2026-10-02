"""Additive candidate recipe index plus measured absent original AG2 namespace.

Original CSV movement rows are retained. Absence is never a donor index, an
empty candidate index, a source lifetime proof, or semantic recipe acceptance.
"""
import csv,json
from pathlib import Path
import context_recipe_inputs_14188_v1 as old
matcher=old.matcher;require=old.require
ORIGINAL=old.ORIGINAL
WRITER='FCE2C02F6A38AC4C2D131B5F217A585DFD26D1E19BF08112B654B397D37AB1DC'
ABSENCE_PROOF=Path(__file__).resolve().parent.parent/'original94e1-pose-namespace-audit-v1/absence-proof.json'
ABSENCE_SHA='70E99549E9F4BBDE90AA97C014E72104FA94695791555C2B4D8C095E20C4C387'

def absence(row,index):
    require(row.get('namespace')=='absent_original_AG2','Explicit original namespace absence required')
    p=Path(row['absence_proof']);require(p.resolve()==ABSENCE_PROOF.resolve() and row['absence_proof_sha256']==ABSENCE_SHA and matcher.sha(p).upper()==ABSENCE_SHA,'Original absence proof differs')
    r=json.loads(p.read_text());require(r.get('schema')=='original94e1-pose-namespace-audit.v1' and r.get('native_launched') is False,'Unsupported absence proof')
    require(r['demo']['sha256']==ORIGINAL and matcher.sha(Path(r['demo']['path'])).upper()==ORIGINAL,'Original absent namespace DEM differs')
    require(r['writer']['sha256']==WRITER and matcher.sha(Path(r['writer']['path'])).upper()==WRITER,'Original exporter differs')
    es=[x for x in r['exports'] if type(x.get('actor')) is int and x['actor']==index];require(len(es)==1,'Original absence export actor missing/duplicate');e=es[0]
    cp=Path(row['csv']);require(cp.resolve()==Path(e['csv']).resolve() and row['csv_sha256']==e['sha256'] and matcher.sha(cp).upper()==e['sha256'],'Original absence CSV differs')
    require(type(e.get('returncode')) is int and e['returncode']==0 and e.get('csv_exists') is True and cp.stat().st_size==e['bytes']<=16*1024*1024,'Original export failed or unbounded')
    require(e['argv']==[r['writer']['path'],'pose',r['demo']['path'],'--entity',str(index),'--from','0','--to','10000000','--output',e['csv']],'Original absence export invocation differs')
    with cp.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);cols=reader.fieldnames
        require(cols and len(cols)==len(set(cols)) and {'tick','slot','payload_len','topology_hex','writes'}<=set(cols),'Absent namespace CSV columns differ')
        require(not any(x.startswith('b') and x[1:].isdigit() for x in cols),'Original absence CSV contains recipe byte columns')
        ticks=[]
        for row0 in reader:
            require(None not in row0 and all(row0.get(k)==v for k,v in [('payload_len',''),('topology_hex',''),('slot','-1'),('writes','0')]),'Original AG2 payload/topology/slot/write is present or malformed')
            t=int(row0['tick']);require(t>=0 and (not ticks or t>ticks[-1]),'Original CSV tick order differs');ticks.append(t)
    obs=e['ag2_namespace_observation'];require(bool(ticks) and len(ticks)==obs['csv_rows'] and [ticks[0],ticks[-1]]==obs['tick_range'] and obs['csv_is_empty'] is False,'Original absence count/range differs')
    return {str(x):matcher.sha(x).upper() for x in [p,cp,Path(r['demo']['path']),Path(r['writer']['path'])]}

def admit(path,candidate,candidate_sha):
    p=Path(path);r=json.loads(p.read_text());require(r.get('schema')=='context-recipe-inputs.14188.v2','Unsupported recipe input manifest')
    require(r.get('candidate')==str(candidate) and r.get('candidate_sha256')==candidate_sha.upper(),'Recipe candidate namespace differs')
    require(set(r.get('actors',{}))=={'143','298'},'Exact two selected source identities required')
    pins={str(p):matcher.sha(p).upper()};indexes={}
    for index,labels in r['actors'].items():
        require(set(labels)=={'candidate_source_graft','original_source'},'Separate candidate/original namespaces required');indexes[int(index)]={}
        for label,row in labels.items():
            h=row['source_full_handle'];require(type(h) is int and 0<h<0xffffffff and h&0x7fff==int(index),'Source manifest handle/index differs')
            if label=='original_source':
                pins.update(absence(row,int(index)));indexes[int(index)][label]=None;continue
            require(row.get('namespace','serialized_AG2')=='serialized_AG2','Candidate AG2 namespace cannot be absent')
            cp,mp=Path(row['csv']),Path(row['manifest']);require(matcher.sha(cp).upper()==row['csv_sha256'] and matcher.sha(mp).upper()==row['manifest_sha256'],'Recipe input SHA differs')
            ix,proof=matcher.load_index(cp,mp,h);require(proof['demo']['sha256'].upper()==candidate_sha.upper() and Path(proof['demo']['path'])==Path(candidate),'Candidate export DEM differs')
            indexes[int(index)][label]=ix;pins[str(cp)]=row['csv_sha256'];pins[str(mp)]=row['manifest_sha256']
            for source in json.loads(mp.read_text(encoding='utf-8-sig'))['sources']:pins[str(Path(source['path']).resolve())]=source['sha256'].upper()
    return r,indexes,pins
