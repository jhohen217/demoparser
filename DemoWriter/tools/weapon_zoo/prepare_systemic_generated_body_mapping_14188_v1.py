"""Read-only six-window/ten-pawn body-state proposal from actual graft lineage.

Builds mappings and boundary/resident audits, never an applied DEM. Internal
contiguous handoffs replace the complete four-field state at the next donor's
first tick. Missing recipient exit fields remain missing and unqualified.
"""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from tools.weapon_zoo.prepare_pawn_body_state_transfer_14188_v1 import descriptors,NAMES
from tools import augment_ag2_schema as schema

ROOT=Path(__file__).resolve().parents[2]
PAWNS=[95,143,152,177,211,213,298,302,326,381]
WINDOWS=['wB','wC','wD','wE','wF1','wF2']

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest().upper()
def write(p,data):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(data,f,indent=2)
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def run_json(binary,args,out):
    r=subprocess.run([str(binary),*[str(a) for a in args]],capture_output=True,text=True,timeout=300)
    with out.with_suffix('.stderr.txt').open('x') as f:f.write(r.stderr)
    require(r.returncode==0,'Read-only export failed: '+r.stderr[-1500:])
    data=json.loads(r.stdout);write(out,data);return data

def lifetime_at(events,entity,ticks):
    ordered=sorted(enumerate(events),key=lambda q:(q[1]['tick'],q[0]))
    life=None;cursor=0;result=[]
    for tick in ticks:
        while cursor<len(ordered) and ordered[cursor][1]['tick']<=tick:
            row=ordered[cursor][1];cursor+=1
            if row['entity']!=entity:continue
            require(row['kind'] in ('create','delete'),'Unsupported lifetime event')
            if row['kind']=='delete':life=None
            else:life=(row['class_id'],row['serial'],row['class_name'])
        require(life is not None,'No living exact source entity at mapped tick')
        result.append(life)
    require(len(set(result))==1,'Mapped body interval crosses a class/generation change')
    return result[0]

def body_descriptors(demo):
    symbols,_,desc,named=schema.unpack(schema.sendtable(Path(demo).read_bytes())[0])
    roots=[v for (name,_),v in named.items() if name=='CCSPlayerPawn']
    require(len(roots)==1,'Ambiguous CCSPlayerPawn root serializer')
    ids=[v for k,_,v,_ in schema.fields(roots[0][1]) if k==3]
    found=[]
    for index,field_id in enumerate(ids):
        f=desc[field_id];child=[symbols[v] for k,_,v,_ in schema.fields(f) if k==7]
        if child==['CBodyComponentBaseAnimGraph']:
            version=next((v for k,_,v,_ in schema.fields(f) if k==8),0)
            found.append((version,index))
    require(len(found)==1,'Unique actual body-component path required')
    version,prefix=found[0]
    return descriptors(demo,version,prefix),{'serializer':'CBodyComponentBaseAnimGraph','version':version,'outer_path':prefix}

def validate_frames(frames,first,last):
    require(type(frames) is list and len(frames)==last-first+1,'Slot frame count differs')
    require([f['target_tick'] for f in frames]==list(range(first,last+1)),'Mapped target interval has a gap/duplicate/order change')
    require(all(type(f['source_tick']) is int and type(f['target_tick']) is int for f in frames),'Mapped ticks must be typed integers')
    require(all(b['source_tick']==a['source_tick']+1 for a,b in zip(frames,frames[1:])),'Mapped donor ticks have a gap/overlap')

def prepare(executor,executor_sha,events_binary,auditor,out):
    require(sha(executor)==executor_sha.upper(),'Executor pin changed')
    e=read(executor);require(e['status']=='completed_all_six_cpu_graft_stages' and e['native_launch'] is False and e['acceptance_passed'] is False,'Executor scope differs')
    require([s['window'] for s in e['stages']]==WINDOWS,'Six-stage order differs')
    final=Path(e['stages'][-1]['output']['output_demo']);require(sha(final)==e['final_sha256'],'Final candidate pin changed')
    out=Path(out).resolve();require(out.is_relative_to((ROOT/'.scratch').resolve()) and not out.exists(),'Proposal output must be new C scratch')
    out.mkdir()
    target_desc,target_schema=body_descriptors(final)
    pins={str(Path(p).resolve()):sha(p) for p in (executor,events_binary,auditor,final,Path(__file__),schema.__file__)}
    target_events=run_json(events_binary,[final],out/'target-events.json')
    mappings=[];windows=[];target_queries=[];donor_rows=[]
    for stage in e['stages']:
        report_path=Path(stage['output']['report']);require(sha(report_path)==stage['output']['report_sha256'],'Stage report pin changed')
        report=read(report_path);window=stage['window'];first=report['coverage_first_old_tick'];last=report['coverage_last_old_tick']
        require(stage['status']=='passed' and len(report['players'])==10 and sorted(p['old_pawn'] for p in report['players'])==PAWNS,'Stage pawn population differs')
        if windows:require(first==windows[-1]['last_tick']+1,'Cumulative window gap/overlap')
        donor=Path(report['capture']);require(sha(donor)==report['capture_sha256'],'Donor capture pin changed')
        source_desc,source_schema=body_descriptors(donor)
        require(all(source_desc[n]['metadata']==target_desc[n]['metadata'] for n in NAMES),'Actual flattened field descriptor semantics differ')
        donor_events=run_json(events_binary,[donor],out/f'{window}-donor-events.json')
        donor_queries=[];count=0
        for player in report['players']:
            pawn=player['old_pawn'];slot=report_path.parent/f'pawn{pawn}-slot-stream.json';s=read(slot)
            require(s['schema']=='ag2-slot-stream-v1' and s['target_pawn']==pawn and s['source_entity']==player['source_entity']
                    and Path(s['source_capture']).resolve()==donor.resolve() and s['body_path']==target_schema['outer_path'],'Slot source/entity/schema join differs')
            validate_frames(s['frames'],first,last)
            tc,ts,tn=lifetime_at(target_events,pawn,list(range(first,last+2)))
            dc,ds,dn=lifetime_at(donor_events,s['source_entity'],[f['source_tick'] for f in s['frames']])
            require(tn==dn=='CCSPlayerPawn' and (tc,ts)==(s['class_id'],s['target_serial']) and ts==player['serial'],'Actual lifetime/class differs from slot graft')
            require(player['frames']==len(s['frames']) and player['capture_gaps']==[] and player['dropped_no_pawn_update']==[],'Original recipe interval lacks complete source coverage')
            mapping={'window':window,'donor_capture':str(donor.resolve()),'donor_sha256':report['capture_sha256'],
                'donor_entity':s['source_entity'],'donor_class':dc,'donor_serial':ds,'target_entity':pawn,'target_class':tc,'target_serial':ts,
                'donor_paths':[source_desc[n]['field_path'] for n in NAMES],'target_paths':[target_desc[n]['field_path'] for n in NAMES],
                'ticks':[{'donor_tick':f['source_tick'],'target_tick':f['target_tick']} for f in s['frames']]}
            mappings.append(mapping);count+=len(s['frames']);pins[str(slot.resolve())]=sha(slot)
            for f in s['frames']:donor_queries.append({'tick':f['source_tick'],'entity_id':s['source_entity'],'class_id':dc,'serial':ds,'field_paths':mapping['donor_paths']})
            for tick in (first-1,last+1):target_queries.append({'tick':tick,'entity_id':pawn,'class_id':tc,'serial':ts,'field_paths':mapping['target_paths']})
        qp=out/f'{window}-donor-queries.json';write(qp,{'queries':donor_queries})
        rows=run_json(auditor,[donor,qp],out/f'{window}-donor-resident.json');require(len(rows)==count*4,'Donor four-field census count differs')
        missing=[r for r in rows if r['value']=='<absent/default>'];donor_rows.extend(rows)
        windows.append({'window':window,'first_tick':first,'last_tick':last,'pawn_ticks':count,'desired_field_writes':count*4,'donor_schema':source_schema,
                        'donor_missing_fields':len(missing),'donor_absence_examples':missing[:10],
                        'exit_tick':last+1,'exit_kind':'next donor four-field handoff' if window!=WINDOWS[-1] else 'recipient restore requires qualification'})
        pins[str(donor.resolve())]=report['capture_sha256'];pins[str(report_path.resolve())]=sha(report_path)
    unique={(q['tick'],q['entity_id']):q for q in target_queries};qp=out/'target-boundary-queries.json';write(qp,{'queries':list(unique.values())})
    target_rows=run_json(auditor,[final,qp],out/'target-boundary-resident.json')
    absent=[r for r in target_rows if r['value']=='<absent/default>'];final_rows=[r for r in target_rows if r['tick']==windows[-1]['exit_tick']]
    require(sum(w['pawn_ticks'] for w in windows)==9990 and len(mappings)==60,'Expected9990 pawn ticks/60 mappings differs')
    proposal={'schema':'systemic-generated-body-state-proposal.14188.v1','native_calls':0,'DEM_written':False,'acceptance_passed':False,
       'candidate':str(final.resolve()),'candidate_sha256':sha(final),'target_schema':target_schema,'windows':windows,'mappings':mappings,
       'coverage':{'first_tick':windows[0]['first_tick'],'last_tick':windows[-1]['last_tick'],'pawn_ticks':9990,'desired_window_field_writes':39960,'actors':PAWNS,'gaps':[],'overlaps':[]},
       'boundary_policy':{'internal_resets':0,'internal_handoffs':5,'handoff':'same target lifetime, replace all four fields using next donor sample at its first tick; no recipient reset at a continuous join',
                          'final_exit_tick':2548,'final_restore_field_writes':40,'final_restore_qualified':False},
       'target_boundary_absent_count':len(absent),'target_boundary_observed_count':len(target_rows)-len(absent),
       'final_exit_fields':final_rows,'native_restore_scope':{'existing_WB326_boundaries_only':[1548,1702],'qualifies_other_pawns':False,'qualifies_final2548':False,
            'requirement':'For absent final XYZ, exact per-actor generation/model-qualified recipient measurements at1548/2548; recipient resident yaw remains wireBits, not native reencoding. Missing donor field also blocks borrowing.'},
       'donor_all_fields_present':all(w['donor_missing_fields']==0 for w in windows),'pins':pins}
    write(out/'proposal.json',proposal)
    return proposal

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--executor',type=Path,required=True);p.add_argument('--executor-sha256',required=True)
    p.add_argument('--events',type=Path,required=True);p.add_argument('--auditor',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=prepare(a.executor,a.executor_sha256,a.events,a.auditor,a.output)
    print(json.dumps({'proposal':str((a.output/'proposal.json').resolve()),'sha256':sha(a.output/'proposal.json'),'pawn_ticks':result['coverage']['pawn_ticks'],'DEM_written':False}))

if __name__=='__main__':main()
