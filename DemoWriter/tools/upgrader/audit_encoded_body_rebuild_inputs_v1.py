"""Cold-check rebuilt body fields and complete living-label coverage.

Reads the external outputs independently of their pose CSVs. Original and
converted body roles remain distinct; no frame offset or native pose is fitted.
"""
import argparse
import collections
import csv
import json
from pathlib import Path
import subprocess
import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .demo_file_io_v1 import pin_demo
from .source_state_deltas_v1 import expand,canonical,verify
from .extract_original_body_inputs_v1 import chain,source_value
from .current_capture_2000927.source_body_projection_v1 import schema_from_demo
from .audit_external_player_state_v1 import class_id
from .external_cs2_upgrader_v1 import wire


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--rebuild',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),
        'Fresh Dockcase cold audit required');io.ordinary_path(a.out.parent,(io.SCRATCH,))
    rr,r=document(a.rebuild);ir,role=document(Path(r['encoded_input']['path']))
    cr,catalog=document(Path(r['original_catalog']['path']))
    io.require(ir==r['encoded_input']and cr==r['original_catalog']==role['original_catalog']
        and r['all_living_recipes_roundtrip'],'Exact complete offline rebuild required')
    clocks=[(v['label'],v['server_tick'])for v in role['clock']];labels=[v[0]for v in clocks]
    reader=role['reader'];io.require(io.pin(reader['path'])==reader,'Exact provenance reader required')
    entries={e['actor']['pawn_wire']:e for e in role['actors']};actors={};label_checks=[]
    for entry in catalog['actors']:
        h=entry['actor']['pawn_wire'];sr,source=document(Path(entry['catalog']['path']))
        er,encoded=document(Path(entries[h]['catalog']['path']))
        io.require(sr==entry['catalog']and er==entries[h]['catalog'],'Original or encoded body role changed')
        verify(encoded['records'],clocks,encoded['source_digest'],encoded['samples'])
        old={t:v for t,_,v in expand(source['records'],clocks)}
        target={t:v for t,_,v in expand(encoded['records'],clocks)}
        expected=[t for t in labels if old[t]['m_iHealth']>0 and old[t]['m_lifeState']==0]
        actor=entry['actor'];actors[h]=dict(actor=actor,original=old,converted=target)
        for name in r['runs']:
            path=a.rebuild.parent/f"temporary-{actor['pawn']}-{name}.csv"
            retained=next(v for v in r['temporary_exports']if v['path']==str(path))
            io.require(io.pin(path)==retained,'Raw recipe export changed before cold coverage check')
            with path.open(newline='')as f:actual=[int(row['tick'])for row in csv.DictReader(f)if row['life_state']=='0']
            io.require(actual==expected,'Every original living label must be present once and in order')
            label_checks.append(dict(pawn=actor['pawn'],role=name,living_labels=len(actual),
                expected_source_labels_exact=True,export=retained))
    observations={};schemas={};query=a.out.with_suffix('.temporary-query.json');definitions=[]
    for name,run in r['runs'].items():
        demo=Path(run['output']['path']);io.require(pin_demo(demo)==run['output'],'Rebuilt output changed')
        data=demo.read_bytes();serializers,schema=schema_from_demo(data,cramjam.snappy.decompress_raw)
        spec=chain(serializers,'CCSPlayerPawn',('CBodyComponent','m_angRotation'));cid=class_id(data,'CCSPlayerPawn')
        frames={i:dict(label=f[2],command=f[1]&~64)for i,f in enumerate(wire.frames(data))if f[1]&~64 in(7,13)}
        total=0;cells=set();schemas[name]=dict(schema=schema,field=spec,class_id=cid)
        for offset in range(0,len(labels),128):
            selected=labels[offset:offset+128]
            queries=[dict(tick=t,entity_id=v['actor']['pawn'],serial=h>>14,class_id=cid,field_paths=[spec['path']])
                for t in selected for h,v in actors.items()]
            query.write_text(json.dumps(dict(queries=queries)),encoding='utf8')
            raw=subprocess.check_output([reader['path'],str(demo),str(query)],timeout=180)
            io.require(len(raw)<8*1024**2,'Bounded angle-only output required');seen=set();rows=json.loads(raw)
            for row in rows:
                h=row['entity_id']|(row['serial']<<14);t=row['tick'];ordinal=row['source_frame_ordinal'];key=(ordinal,h)
                meta=frames.get(ordinal)
                io.require(h in actors and t in selected and row['class_id']==cid and row['field_path']==spec['path']
                    and row['schema_type']==spec['schema_type']and meta==dict(label=t,command=row['source_frame_command'])
                    and key not in seen,'Exact unique physical output angle required')
                seen.add(key);actual=source_value(row['value'])
                expected=actors[h]['original'][t]['m_angRotation']if name=='baseline'else actors[h]['converted'][t]['body_rotation']
                io.require(canonical(actual)==canonical(expected),'External converter changed its declared source body role')
                cells.add((t,h));total+=1
            expected_frames=sum(meta['label']in selected for meta in frames.values())
            io.require(len(rows)==expected_frames*len(actors),'Every output physical copy needs an angle observation')
            definitions.append(dict(role=name,first=selected[0],last=selected[-1],field_observations=len(rows)))
        io.require(len(cells)==role['scheduled_cells'],'Every whole-history body cell needs exact external output readback')
        observations[name]=dict(physical_angles_exact=total,unique_cells=len(cells))
        print(json.dumps(dict(role=name,**observations[name])),flush=True)
    io.require(io.pin(a.rebuild)==rr and io.pin(reader['path'])==reader,'Cold audit inputs changed')
    doc=dict(schema='encoded-body-low2-input-audit.v1',producer=io.pin(__file__),rebuild=rr,encoded_input=ir,
        original_catalog=cr,reader=reader,schemas=schemas,living_label_checks=label_checks,
        observations=observations,audit_batches=definitions,all_living_source_labels_exact=True,
        all_rebuilt_body_roles_exact=True,query_reproduction='For every declared label/actor, query the one schema-derived body path with exact class/serial; no raw field export retained.',
        temporary_query=io.pin(query),native_qualified=False,conversion_qualified=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(doc,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),observations=observations)))


if __name__=='__main__':main()
