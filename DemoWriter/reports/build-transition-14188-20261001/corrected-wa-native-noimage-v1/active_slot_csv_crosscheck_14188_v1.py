"""Independent field-history active-slot topology check. No last-write fallback."""
import ast,csv,json,re
from pathlib import Path
import context_recipe_inputs_14188_v3 as previous
require=previous.require;sha=previous.matcher.sha
WRITER_SHA='9FE66D90DDDF3D89126841319B57D3C59E1F041D9B7597D3AD1447DF22E92DEA'
def parse_fields(text):
    rows=[];tick=None
    for line in text.splitlines():
        m=re.fullmatch(r'  tick (-?\d+)',line)
        if m:tick=int(m[1]);continue
        if ' path ' not in line:continue
        m=re.fullmatch(r'\s+(.+?)\s+(U32\(\d+\)|I32\(-?\d+\)|Binary\(\[[\d, ]*\]\)|Bytes\([0-9a-fA-F]*\))\s+path (\[[\d, -]*\]) bits \d+:[0-9a-fA-F]*',line)
        require(m is not None and tick is not None,'Malformed current field history row')
        name,value,path=m.groups();path=ast.literal_eval(path)
        if value.startswith('Binary('):value=bytes(ast.literal_eval(value[7:-1])).hex()
        elif value.startswith('Bytes('):value=value[6:-1].lower()
        else:value=int(value[4:-1])
        rows.append((tick,name,path,value))
    return rows
def crosscheck(csv_path,histories):
    topology=parse_fields(histories['topology']);slots=parse_fields(histories['active_slot']);lengths=parse_fields(histories['vector_lengths'])
    require(topology and slots and lengths,'Whole resident histories absent')
    parents={tuple(p[:-2]) for _,n,p,v in topology if n.endswith('.m_topology') and len(p)>=3};require(len(parents)==1,'Topology pool path ambiguous')
    parent=next(iter(parents));body=parent[:-1]
    require(all(n.endswith('.m_topology') and tuple(p[:-2])==parent and type(v) is str and v for _,n,p,v in topology),'Topology row wrong type/path')
    require(all(n.endswith('.m_nSerializePoseRecipeAG2ActiveSlot') and tuple(p[:-1])==body and type(v) is int for _,n,p,v in slots),'Active selector row wrong type/path')
    lengths=[r for r in lengths if tuple(r[2])==parent];require(lengths,'Topology vector lengths absent')
    events={}
    for kind,items in [('length',lengths),('topology',topology),('slot',slots)]:
        for t,n,p,v in items:events.setdefault(t,[]).append((kind,p,v))
    # Collection length is applied before its children at a packet tick. Each
    # stream preserves original occurrence order, including shrink/zero writes.
    table={};active=None;size=None;seen=set();results=[]
    with Path(csv_path).open(newline='',encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    require(rows and [int(r['tick']) for r in rows]==sorted({int(r['tick']) for r in rows}),'CSV empty/duplicate/unsorted')
    cursor=iter(sorted(events.items()));event=next(cursor,None)
    for row in rows:
        t=int(row['tick'])
        while event is not None and event[0]<=t:
            for kind,p,v in event[1]:
                if kind=='length':
                    require(type(v) is int and 0<=v<=4096,'Invalid pool length');size=v;table={i:x for i,x in table.items() if i<size}
                elif kind=='topology':
                    i=p[-2];require(type(i) is int and 0<=i and size is not None and i<size,'Topology outside current vector');table[i]=v
                else:active=v
            event=next(cursor,None)
        declared=row['slot'];top=row['topology_hex'].lower()
        if not declared and not top:continue
        require(declared and type(active) is int and int(declared)==active and size is not None and 0<=active<size,'CSV selector not resident active slot')
        require(active in table and table[active]==top and bool(top),'CSV topology differs from resident selected topology')
        seen.add(t);results.append({'tick':t,'active_slot':active,'resident_pool_size':size,'topology_hex':top})
    require(results,'No active resident CSV rows qualified')
    return {'schema':'active-slot-csv-field-history-check.14188.v1','pass':True,'checked_rows':len(results),'tick_range':[results[0]['tick'],results[-1]['tick']],'rows':results,'vector_length_writes':len(lengths),'resident_active_slot_only':True,'last_written_topology_fallback':False}
def admit_proof(row,candidate,candidate_sha):
    p=Path(row['active_slot_proof']);require(sha(p).upper()==row['active_slot_proof_sha256'],'Active-slot proof pin differs');r=json.loads(p.read_text())
    require(r.get('schema')=='active-slot-csv-provenance.14188.v1' and r.get('candidate')==str(candidate) and r.get('candidate_sha256')==candidate_sha.upper(),'Resident proof candidate differs')
    require(r['writer']['sha256']==WRITER_SHA and sha(r['writer']['path']).upper()==WRITER_SHA,'Current active-topology writer not qualified')
    require(r['csv']['path']==row['csv'] and r['csv']['sha256']==row['csv_sha256'],'Resident proof CSV differs')
    pins={str(p):sha(p).upper()}
    for source in r['inputs']:
        require(sha(source['path']).upper()==source['sha256'],'Resident proof source changed');pins[source['path']]=source['sha256']
    require(r['entity']==row['source_entity'] and r['declared_interval']==[0,10000000],'Resident proof namespace/interval differs')
    histories={}
    for key,field in [('topology','m_topology'),('active_slot','m_nSerializePoseRecipeAG2ActiveSlot'),('vector_lengths','<vector length>')]:
        entry=r['histories'][key];require(entry['returncode']==0 and entry['argv']==[r['writer']['path'],'fields',str(candidate),'--entity',str(r['entity']),'--from','0','--to','10000000','--only',field,'--raw'],'Resident field export invocation differs')
        require(sha(entry['stdout']['path']).upper()==entry['stdout']['sha256'] and sha(entry['stderr']['path']).upper()==entry['stderr']['sha256'],'Resident raw history changed')
        pins[entry['stdout']['path']]=entry['stdout']['sha256'];pins[entry['stderr']['path']]=entry['stderr']['sha256'];histories[key]=Path(entry['stdout']['path']).read_text()
    require(crosscheck(row['csv'],histories)==r['check'],'Resident active-slot check no longer reproduces')
    return pins
