"""Audit every physical original pawn-parent field without inferring noclip.

Ordinary/checkpoint observations retain their own frame identities. Compact
histograms and first witnesses replace a redundant full raw-field export.
"""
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
from .extract_original_body_inputs_v1 import chain
from .audit_external_player_state_v1 import class_id


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    for name in('catalog','out'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args(argv);fresh_directory(a.out);cr,c=document(a.catalog)
    io.require(pin_demo(c['source']['path'])==c['source'],'Original demo unchanged')
    reader=c['packet_reader'];io.require(io.pin(reader['path'])==reader,'Exact provenance reader required')
    data=Path(c['source']['path']).read_bytes();serializers,schema=schema_from_demo(data,cramjam.snappy.decompress_raw)
    descriptor=chain(serializers,'CCSPlayerPawn',('CBodyComponent','m_hParent'));pc=class_id(data,'CCSPlayerPawn')
    controller_fields=[f['var_name']for key,fs in serializers.items()if key[0]=='CCSPlayerController'for f in fs]
    io.require('m_bNoClipEnabled'not in controller_fields,'Original noclip schema inventory changed')
    physical={f['ordinal']:f for f in c['source_packet_frames']};clock={r['label']:r for r in c['clock']}
    actors={r['actor']['pawn_wire']:r['actor']for r in c['actors']};labels=sorted(clock)
    a.out.mkdir();query=a.out/'temporary-query.json';counts=collections.Counter();first={};batches=[];unknown=[]
    actor_counts={wire:collections.Counter()for wire in actors};observed=0
    for start in range(0,len(labels),128):
        selected=labels[start:start+128]
        query.write_text(json.dumps(dict(queries=[dict(tick=t,entity_id=actor['pawn'],serial=wire>>14,class_id=pc,
            field_paths=[descriptor['path']])for t in selected for wire,actor in actors.items()])),encoding='utf8')
        raw=subprocess.check_output([reader['path'],c['source']['path'],str(query)],timeout=180)
        io.require(len(raw)<4*1024**2,'Bounded one-field original reply required');rows=json.loads(raw);seen=set()
        for r in rows:
            frame=r['source_frame_ordinal'];meta=physical.get(frame);wire=r['entity_id']|(r['serial']<<14);key=(frame,wire)
            io.require(meta is not None and meta['label']==r['tick']and meta['command']==r['source_frame_command']
                and r['tick']in selected and r['class_id']==pc and wire in actors and r['field_path']==descriptor['path']
                and r['schema_type']==descriptor['schema_type']and key not in seen,'Exact unique physical parent observation required')
            seen.add(key);counts[r['value']]+=1;actor_counts[wire][r['value']]+=1;first.setdefault(r['value'],r)
            if r['value']!='U32(16777215)':unknown.append(r)
        expected={(f['ordinal'],wire)for f in physical.values()if f['label']in selected for wire in actors}
        io.require(seen==expected,'Complete physical parent fields required,including checkpoint alternatives')
        observed+=len(rows);batches.append(dict(first_label=selected[0],last_label=selected[-1],physical_fields=len(rows)))
        if start%512==0:print(json.dumps(dict(labels_done=start+len(selected),physical_fields=observed)),flush=True)
    io.require(pin_demo(c['source']['path'])==c['source']and io.pin(reader['path'])==reader and io.pin(a.catalog)==cr,'Original inputs changed')
    result=dict(schema='original-scene-parent-catalog.v1',producer=io.pin(__file__),original_catalog=cr,source=c['source'],reader=reader,
        source_schema=schema,descriptor=descriptor,labels=len(labels),logical_actor_cells=len(labels)*len(actors),physical_fields=observed,
        counts=dict(counts),first_witnesses=first,non_sentinel_or_unknown_rows=unknown,
        actors=[dict(actor=actors[w],counts=dict(v))for w,v in actor_counts.items()],batches=batches,
        every_physical_snapshot_checked=True,wire_sentinel_observed_everywhere=not unknown,
        original_controller_noclip_field_present=False,
        conclusion='This inventories the recorded parent handle only. A wire sentinel is not by itself a proof of native scene-pointer resolution; the private controller noclip flag remains unobserved.',
        actual_type_equals_network_proven=False,conversion_qualified=False)
    out=a.out/'catalog.json'
    with out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(out),physical_fields=observed,counts=dict(counts),temporary_query=str(query))),flush=True)


if __name__=='__main__':main()
