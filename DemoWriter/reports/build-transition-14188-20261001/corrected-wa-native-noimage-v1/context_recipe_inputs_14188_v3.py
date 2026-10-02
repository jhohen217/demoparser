"""Explicit source-wire14 namespaces, measured absent original AG2 export."""
import json
from pathlib import Path
import context_recipe_inputs_14188_v2 as previous
import source_wire14_recipe_index_14188_v1 as wire
matcher=previous.matcher;require=previous.require

def admit(path,candidate,candidate_sha):
    p=Path(path);r=json.loads(p.read_text());require(r.get('schema')=='context-recipe-inputs.14188.v3','Unsupported recipe input manifest')
    require(r.get('candidate')==str(candidate) and r.get('candidate_sha256')==candidate_sha.upper(),'Recipe candidate namespace differs')
    require(set(r.get('actors',{}))=={'143','298'},'Exact two selected source identities required')
    pins={str(p):matcher.sha(p).upper()};indexes={}
    for key,labels in r['actors'].items():
        index=int(key);require(set(labels)=={'candidate_source_graft','original_source'},'Separate candidate/original namespaces required');indexes[index]={}
        identities=[]
        for label,row in labels.items():
            pins.update(wire.identity(row,index));identities.append(row['source_full_handle'])
            if label=='original_source':pins.update(previous.absence(row,index));indexes[index][label]=None;continue
            require(row.get('namespace','serialized_AG2')=='serialized_AG2','Candidate AG2 namespace cannot be absent')
            cp,mp=Path(row['csv']),Path(row['manifest']);require(matcher.sha(cp).upper()==row['csv_sha256'] and matcher.sha(mp).upper()==row['manifest_sha256'],'Recipe input SHA differs')
            ix,proof,ip=wire.load_index(cp,mp,row,index);require(proof['demo']['sha256'].upper()==candidate_sha.upper() and Path(proof['demo']['path'])==Path(candidate),'Candidate export DEM differs');indexes[index][label]=ix;pins.update(ip);pins[str(cp)]=row['csv_sha256'];pins[str(mp)]=row['manifest_sha256']
        require(len(set(identities))==1,'Candidate/original source generations differ')
    return r,indexes,pins
