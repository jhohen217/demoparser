"""Source DEM wire14 index admission; never change the native15 matcher.

The original actor generation is independently tied to its ordinary create.
Candidate export has its own DEM/CSV provenance. This source proof is not an
independent candidate lifetime proof or a native runtime handle comparison.
"""
import csv,json
from pathlib import Path
import context_recipe_inputs_14188_v2 as previous
matcher=previous.matcher;require=previous.require
PROOF=Path(__file__).resolve().parent.parent/'source-wire14-pose-identity-proof-v1/proof.json'
PROOF_SHA='FC91FB8E200A3C030BB5372146A919E48E33A95D5CE0EFA76A9A373EDB877FA4'

def identity(row,index):
    h=row.get('source_full_handle');serial=row.get('source_serial')
    require(row.get('source_namespace')=='source_demo_wire14' and row.get('source_index_bits')==14 and type(row.get('source_index_bits')) is int,'Explicit source wire14 namespace required')
    require(type(h) is int and 0<h<0xffffffff and type(serial) is int and serial>=0 and row.get('source_entity')==index and type(row.get('source_entity')) is int and h==(serial<<14)|index and h&0x3fff==index,'Source wire14 full serial/entity differs')
    p=Path(row['source_identity_proof']);require(p.resolve()==PROOF.resolve() and row['source_identity_proof_sha256']==PROOF_SHA and matcher.sha(p).upper()==PROOF_SHA,'Source generation proof differs')
    r=json.loads(p.read_text());require(r.get('schema')=='source-wire14-pose-identity-proof.v1' and r.get('native_launched') is False and type(r.get('returncode')) is int and r['returncode']==0,'Source identity proof provenance differs')
    require(r['demo']['sha256']==previous.ORIGINAL and r['inspector']['sha256']=='F5254DF33648EF1A362CB859C97483F88FF8F026812AF669184F82AFD18B4D8A','Source generation DEM/inspector differs')
    paths=[p]
    for k in ('demo','inspector','events','stderr'):
        q=Path(r[k]['path']);require(matcher.sha(q).upper()==r[k]['sha256'] and q.stat().st_size==r[k]['bytes'],'Source generation input changed');paths.append(q)
    require(r['argv']==[r['inspector']['path'],r['demo']['path']],'Source generation inspector invocation differs')
    declared=r['identities'][str(index)];require(declared['source_full_handle']==h and declared['source_serial']==serial and declared['source_entity']==index,'Source generation serial differs')
    events=json.loads(Path(r['events']['path']).read_text());ordinary=[e for e in events if e.get('entity')==index and e.get('kind')=='create' and e.get('checkpoint') is False]
    require(len(ordinary)==1 and ordinary[0]==declared['ordinary_create'] and ordinary[0]['serial']==serial and ordinary[0]['class_name']=='CCSPlayerPawn' and not any(e.get('entity')==index and e.get('kind')=='delete' for e in events),'Source actor lifetime is absent/reused/ambiguous')
    return {str(p):matcher.sha(p).upper() for p in paths}

def load_index(cp,mp,row,index):
    pins=identity(row,index);m=json.loads(mp.read_text(encoding='utf-8-sig'))
    require(m.get('schema')=='numeric-source-wire14-recipe-csv-provenance.v1','Explicit source-wire14 CSV manifest required')
    for k in ('source_namespace','source_index_bits','source_entity','source_serial','source_full_handle','source_identity_proof','source_identity_proof_sha256'):require(m.get(k)==row[k],'CSV source identity declaration differs: '+k)
    verified={}
    require(type(m.get('sources')) is list and bool(m['sources']),'CSV provenance sources missing')
    for source in m['sources']:
        p=Path(source['path']).resolve();require(p not in verified and matcher.sha(p)==source['sha256'].lower(),'CSV provenance source changed/duplicate')
        if 'bytes' in source:require(p.stat().st_size==source['bytes'],'CSV provenance source size differs')
        verified[p]=source;pins[str(p)]=source['sha256'].upper()
    require(cp.resolve() in verified,'CSV not pinned in provenance')
    command=m.get('csv_origin',{}).get('command');require(type(command) is list and len(command)==11 and all(type(x) is str for x in command) and command[1]=='pose','Whole CSV export command missing')
    writer,demo=Path(command[0]).resolve(),Path(command[2]).resolve();require(writer in verified and demo in verified and demo.suffix.lower()=='.dem','CSV export DEM/writer not pinned')
    args=command[3:];require(len(set(args[::2]))==4,'Duplicate export options');options=dict(zip(args[::2],args[1::2]));require(set(options)=={'--entity','--from','--to','--output'},'Unknown export options')
    require(int(options['--entity'])==index and Path(options['--output']).resolve()==cp.resolve() and m.get('declared_export_interval')==[0,10000000] and int(options['--from'])==0 and int(options['--to'])==10000000,'Limited or differently targeted export not admitted')
    with cp.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);require(reader.fieldnames and len(reader.fieldnames)==len(set(reader.fieldnames)),'Missing/duplicate CSV columns');ix,ticks=matcher.csv_index(reader)
    require(m.get('rows')==len(ticks) and m.get('actual_csv_tick_range')==[ticks[0],ticks[-1]],'CSV count/range differs')
    return ix,{'demo':matcher.pin(demo),'writer':matcher.pin(writer),'source_namespace':'source_demo_wire14','source_full_handle':row['source_full_handle'],'source_serial':row['source_serial'],'source_entity':index},pins
