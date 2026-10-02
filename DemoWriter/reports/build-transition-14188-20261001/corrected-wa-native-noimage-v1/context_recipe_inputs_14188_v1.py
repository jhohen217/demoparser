"""Pinned whole-demo CSV namespaces; never equate wire handles with runtime.

The manifest provides source-generation provenance. CSV byte matching does not
independently verify that generation or infer native consumption clock phase.
"""
import json
from pathlib import Path
from audit_context_pose_14188_v1 import matcher,require
ORIGINAL='94E1E6E920A6658D4CE88009C232E0DB86CDFC8845D40CFDA7958EA0FAB3BBDD'
def admit(path,candidate,candidate_sha):
    p=Path(path);r=json.loads(p.read_text());require(r.get('schema')=='context-recipe-inputs.14188.v1','Unsupported recipe input manifest')
    require(r.get('candidate')==str(candidate) and r.get('candidate_sha256')==candidate_sha.upper(),'Recipe candidate namespace differs')
    require(set(r.get('actors',{}))=={'143','298'},'Exact two selected source identities required')
    pins={str(p):matcher.sha(p).upper()};indexes={}
    for index,labels in r['actors'].items():
        require(set(labels)=={'candidate_source_graft','original_source'},'Separate candidate/original namespaces required');indexes[int(index)]={}
        for label,row in labels.items():
            csv,manifest=Path(row['csv']),Path(row['manifest']);h=row['source_full_handle']
            require(type(h) is int and h&0x7fff==int(index),'Source manifest handle/index differs')
            require(matcher.sha(csv).upper()==row['csv_sha256'] and matcher.sha(manifest).upper()==row['manifest_sha256'],'Recipe input SHA differs')
            ix,proof=matcher.load_index(csv,manifest,h)
            want=candidate_sha.upper() if label=='candidate_source_graft' else ORIGINAL
            require(proof['demo']['sha256'].upper()==want,'Recipe export belongs to another DEM')
            if label=='candidate_source_graft':require(Path(proof['demo']['path'])==Path(candidate),'Candidate export path differs')
            indexes[int(index)][label]=ix;pins[str(csv)]=row['csv_sha256'];pins[str(manifest)]=row['manifest_sha256']
            m=json.loads(manifest.read_text(encoding='utf-8-sig'))
            for source in m['sources']:pins[str(Path(source['path']).resolve())]=source['sha256'].upper()
    return r,indexes,pins
