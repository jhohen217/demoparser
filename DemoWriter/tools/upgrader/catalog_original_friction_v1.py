"""Read the original entity-friction scalar at every physical pawn snapshot."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .dockcase_output_path_v1 import fresh_directory
from .demo_file_io_v1 import pin_demo
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .extract_original_body_inputs_v1 import chain,source_value
from .audit_external_player_state_v1 import class_id
from .source_state_deltas_v1 import States,verify,canonical


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for n in('catalog','out'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,c=document(a.catalog)
    io.require(pin_demo(c['source']['path'])==c['source']and io.pin(c['packet_reader']['path'])==c['packet_reader'],'Exact original inputs required')
    data=Path(c['source']['path']).read_bytes();ss,schema=schema_from_demo(data,cramjam.snappy.decompress_raw)
    desc=chain(ss,'CCSPlayerPawn',('m_flFriction',));pc=class_id(data,'CCSPlayerPawn');actors={r['actor']['pawn_wire']:r['actor']for r in c['actors']}
    encoders={wire:States()for wire in actors};clock={r['label']:r for r in c['clock']};physical={r['ordinal']:r for r in c['source_packet_frames']}
    labels=sorted(clock);a.out.mkdir();query=a.out/'temporary-query.json';counts=collections.Counter();copies=0;alternates=[]
    for start in range(0,len(labels),128):
        selected=labels[start:start+128];query.write_text(json.dumps(dict(queries=[dict(tick=t,entity_id=actor['pawn'],serial=wire>>14,class_id=pc,field_paths=[desc['path']])for t in selected for wire,actor in actors.items()])),encoding='utf8')
        raw=subprocess.check_output([c['packet_reader']['path'],c['source']['path'],str(query)],timeout=180)
        io.require(len(raw)<4*1024**2,'Bounded one-field reply required');rows=json.loads(raw);seen=set();values={}
        for row in rows:
            wire=row['entity_id']|(row['serial']<<14);ordinal=row['source_frame_ordinal'];meta=physical[ordinal];key=ordinal,wire
            io.require(row['tick']in selected and meta['label']==row['tick']and meta['command']==row['source_frame_command']
                and row['class_id']==pc and wire in actors and row['field_path']==desc['path']and row['schema_type']==desc['schema_type']and key not in seen,'Exact unique original scalar field required')
            seen.add(key);values[key]=None if row['value']=='<absent/default>'else source_value(row['value']);counts[row['value']]+=1
        expected={(f['ordinal'],wire)for f in physical.values()if f['label']in selected for wire in actors};io.require(seen==expected,'Every physical friction field required')
        for t in selected:
            primary=clock[t]['selected_frame_ordinal']
            for wire in actors:
                value=values[primary,wire];encoders[wire].observe(t,clock[t]['server_tick'],dict(m_flFriction=value))
                for f in physical.values():
                    if f['label']==t and f['ordinal']!=primary and canonical(values[f['ordinal'],wire])!=canonical(value):
                        alternates.append(dict(frame=f,actor=actors[wire],value=values[f['ordinal'],wire],primary_value=value))
        copies+=len(rows)
        if start%1024==0:print(json.dumps(dict(labels_done=start+len(selected),physical_fields=copies)),flush=True)
    clocks=[(r['label'],r['server_tick'])for r in c['clock']];outputs=[]
    for wire,e in encoders.items():
        digest=e.digest.hexdigest().upper();verify(e.records,clocks,digest,len(labels))
        outputs.append(dict(actor=actors[wire],records=e.records,source_digest=digest,samples=e.samples))
    io.require(io.pin(a.catalog)==cr and pin_demo(c['source']['path'])==c['source'],'Original source changed')
    result=dict(schema='original-entity-friction-catalog.v1',producer=io.pin(__file__),original_catalog=cr,source=c['source'],reader=c['packet_reader'],source_schema=schema,
        descriptor=desc,actors=outputs,physical_fields=copies,logical_actor_cells=len(labels)*len(actors),counts=dict(counts),alternate_differences=alternates,
        role='Recorded entity m_flFriction only; not sv_friction,sv_stopspeed,surface friction or raw input commands.',conversion_qualified=False,temporary_query=str(query))
    out=a.out/'catalog.json'
    with out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(out),physical_fields=copies,counts=dict(counts))))


if __name__=='__main__':main()
