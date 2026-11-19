"""Write and cold-read a complete draft body timeline; never a promoted demo.

Original fields stay a separate provenance role. Downstream Aim generation
must consume the decoded converted-body role, not the unquantized request.
All selected non-body fields, physical checkpoint copies, clocks and events
are checked against the qualified original catalog.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .source_state_deltas_v1 import States,expand,canonical,verify
from .extract_original_body_inputs_v1 import source_value
from .external_cs2_upgrader_v1 import event_rows,wire
from .audit_external_player_state_v1 import class_id

ERROR_BOUND=.0002


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in ('draft','writer','out'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--writer-sha256',required=True)
    a=p.parse_args(argv);fresh_directory(a.out)
    dr,draft=document(a.draft);cr,c=document(Path(draft['original_catalog']['path']))
    io.require(cr==draft['original_catalog']and not draft['conversion_qualified']
        and draft['whole_observed_timelines'],'Explicit complete draft with pinned original required')
    source=c['source'];io.require(pin_demo(source['path'])==source==draft['source'],'Untouched original source required')
    writer=io.pin(a.writer);io.require(writer['sha256']==a.writer_sha256.upper(),'Exact new whole-history writer required')
    reader=c['packet_reader'];io.require(io.pin(reader['path'])==reader,'Exact physical-provenance reader required')
    fields=c['fields'];reverse={tuple(v['path']):k for k,v in fields.items()}
    body_path=fields['m_angRotation']['path'];clocks=[(r['label'],r['server_tick'])for r in c['clock']]
    labels=[t for t,_ in clocks];clock={r['label']:r for r in c['clock']}
    physical={r['ordinal']:r for r in c['source_packet_frames']}
    alternatives={r['frame']['ordinal']:r for r in c['alternate_snapshots']}
    originals={r['actor']['pawn_wire']:r for r in c['actors']};loaded={}
    for entry in draft['actors']:
        handle=entry['actor']['pawn_wire'];old=originals[handle]
        ref,original=document(Path(old['catalog']['path']));rr,requested=document(Path(entry['catalog']['path']))
        io.require(ref==old['catalog']and rr==entry['catalog']and entry['actor']==old['actor'],
            'Exact original and draft generations required')
        states={t:v for t,_,v in expand(original['records'],clocks)}
        requests={r['label']:r for r in requested['rows']}
        io.require(list(requests)==labels and all(canonical(requests[t]['original'])==canonical(states[t]['m_angRotation'])for t in labels),
            'Complete exact original angle lineage required')
        loaded[handle]=dict(actor=entry['actor'],states=states,requests=requests,encoded=States(),errors=0.)
    io.require(set(loaded)==set(originals)and len(loaded)==10,'All original pawn timelines required')
    for alt in alternatives.values():
        for r in alt['actor_changes']:
            io.require('m_angRotation'not in r['values'],
                'Original checkpoint/ordinary body angles disagree; separate target policy required')
    cid=class_id(Path(source['path']).read_bytes(),'CCSPlayerPawn')
    a.out.mkdir();schedule=a.out/'schedule.json';writes=0
    with schedule.open('x',encoding='utf8')as stream:
        stream.write('{"writes":[')
        for t in labels:
            for handle,v in loaded.items():
                if writes:stream.write(',')
                json.dump(dict(tick=t,entity_index=v['actor']['pawn'],class_id=cid,
                    serial=handle>>14,field_path=body_path,angles=v['requests'][t]['converted'],max_abs_error=ERROR_BOUND),stream,separators=(',',':'))
                writes+=1
        stream.write(']}\n')
    candidate=a.out/'draft-source.dem'
    run=subprocess.run([str(a.writer),source['path'],str(schedule),str(candidate)],capture_output=True,timeout=600)
    (a.out/'writer.log').write_bytes(run.stdout+run.stderr)
    io.require(run.returncode==0,'Whole-history writer refused: '+run.stderr.decode(errors='replace')[-3000:])
    before=list(wire.frames(Path(source['path']).read_bytes()));after=list(wire.frames(candidate.read_bytes()))
    io.require(len(before)==len(after)and all((l[1]&~64,l[2])==(r[1]&~64,r[2])for l,r in zip(before,after)),
        'All physical frame kinds/order/labels required unchanged')
    changed=[i for i,(l,r)in enumerate(zip(before,after))if l[4]!=r[4]]
    io.require(all(i in physical for i in changed),'Only declared original entity frames may change')
    events=event_rows(Path(source['path']));io.require(event_rows(candidate)==events,'All source events must remain exact')
    query=a.out/'temporary-query.json';batches=[];observations=0;nonbody=0;copies=0
    for offset in range(0,len(labels),64):
        selected=labels[offset:offset+64]
        queries=[dict(tick=t,entity_id=v['actor']['pawn'],serial=h>>14,class_id=cid,
            field_paths=[d['path']for d in fields.values()])for t in selected for h,v in loaded.items()]
        query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
        raw=subprocess.check_output([reader['path'],str(candidate),str(query)],timeout=180)
        io.require(len(raw)<32*1024**2,'Bounded complete timeline batch required')
        rows=json.loads(raw);observations+=len(rows);seen=set();actual={};snapshot_angles={}
        for row in rows:
            ordinal=row['source_frame_ordinal'];meta=physical.get(ordinal);t=row['tick'];h=row['entity_id']|(row['serial']<<14)
            name=reverse[tuple(row['field_path'])];identity=(ordinal,h,name)
            io.require(meta is not None and meta['label']==t and meta['command']==row['source_frame_command']
                and t in selected and h in loaded and identity not in seen and row['class_id']==cid
                and row['schema_type']==fields[name]['schema_type'],'Exact unique typed physical field observation required')
            seen.add(identity);value=None if row['value']=='<absent/default>'else source_value(row['value'])
            v=loaded[h];expected=v['states'][t][name]
            if ordinal in alternatives:
                alternate=next(r for r in alternatives[ordinal]['actor_changes']if r['pawn_wire']==h)
                expected=alternate['values'].get(name,expected)
            if name=='m_angRotation':
                wanted=v['requests'][t]['converted']
                io.require(type(value)is list and len(value)==3,'Decoded body QAngle required')
                error=max(abs(got-want)for got,want in zip(value,wanted))
                io.require(error<=ERROR_BOUND,'Encoded angle differs beyond sealed bound')
                v['errors']=max(v['errors'],error);snapshot_angles[ordinal,h]=value;copies+=1
                if ordinal==clock[t]['selected_frame_ordinal']:actual[t,h]=value
            else:
                io.require(canonical(value)==canonical(expected),'Non-body original field changed: '+str(identity))
                nonbody+=1
        frame_ordinals=[o for o,r in physical.items()if r['label']in selected]
        io.require(len(seen)==len(frame_ordinals)*len(loaded)*len(fields),
            'Every selected field of every physical source copy required')
        for ordinal in frame_ordinals:
            t=physical[ordinal]['label']
            for h in loaded:io.require(snapshot_angles[ordinal,h]==actual[t,h],
                'Ordinary and checkpoint target body copies differ')
        for t in selected:
            for h,v in loaded.items():
                request=v['requests'][t];aim=request['aim']
                v['encoded'].observe(t,clock[t]['server_tick'],dict(body_rotation=actual[t,h],
                    effective_aim=None if aim is None else [aim['pitch'],aim['yaw'],0.],draft_status=request['status']))
        batches.append(dict(first=selected[0],last=selected[-1],physical_frames=len(frame_ordinals),
            fields=len(rows),response_bytes=len(raw)))
        if offset%512==0:print(json.dumps(dict(labels_done=offset+len(selected),fields=observations)),flush=True)
    outputs=[]
    for h,v in loaded.items():
        e=v['encoded'];digest=e.digest.hexdigest().upper();verify(e.records,clocks,digest,len(labels))
        path=a.out/f"encoded-pawn-{v['actor']['pawn']}-{h>>14}.json"
        with path.open('x',encoding='utf8')as f:json.dump(dict(schema='encoded-body-frame-actor.v1',
            actor=v['actor'],records=e.records,source_digest=digest,samples=e.samples),f,separators=(',',':'))
        outputs.append(dict(actor=v['actor'],catalog=io.pin(path),samples=e.samples,
            digest=digest,max_decoded_angle_error=v['errors']))
    io.require(pin_demo(source['path'])==source and io.pin(a.draft)==dr and io.pin(a.writer)==writer
        and io.pin(reader['path'])==reader,'Pinned input changed during construction')
    doc=dict(schema='encoded-body-frame-input.v1',producer=io.pin(__file__),draft=dr,original_catalog=cr,
        original_source=source,converted_source=pin_demo(candidate),writer=writer,reader=reader,
        schedule=io.pin(schedule),actors=outputs,clock=c['clock'],scheduled_cells=writes,
        physical_body_observations=copies,nonbody_observations_exact=nonbody,field_observations=observations,
        changed_physical_frames=changed,events_exact=len(events),audit_batches=batches,
        original_and_converted_roles_distinct=True,decoded_angles_required_for_downstream_aim=True,
        all_selected_nonbody_fields_exact=True,all_checkpoint_angles_exact=True,
        max_abs_angle_error=ERROR_BOUND,source_packet_gaps=c['source_packet_gaps'],
        downstream_integration_complete=False,native_qualified=False,production_ready=False,conversion_qualified=False,
        retention='Keep this single encoded role catalog and draft DEM until the downstream recipe rebuild and native gates have a checked successor. Schedule/query are temporary after audit.')
    path=a.out/'encoded-input.json'
    with path.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(report=io.pin(path),cells=writes,physical_body_copies=copies,nonbody_fields_exact=nonbody)))


if __name__=='__main__':main()
