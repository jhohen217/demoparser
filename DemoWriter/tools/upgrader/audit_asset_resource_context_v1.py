"""Bind observed task widths to the recorded graph's ordered asset names.

Recipe version alone does not identify a resource table. This audit follows
actual table chronology and preserves all trailing graph userdata as opaque.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from .current_capture_2000935.current_animation_table_chronology_DATA_v1 import census
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .task_resource_index_map_v1 import ResourceIndexMap
from .current_graph_resource_bank_v1 import compiled_name

GRAPH='animation/graphs/worldmodel/worldmodel.vnmgraph'


def graph_resources(blob):
    if type(blob)is not bytes or not 8<len(blob)<=1024**2:
        raise ValueError('Bounded graph asset userdata required')
    version,count=struct.unpack_from('<II',blob)
    if version!=1 or not 1<=count<=4096:raise ValueError('Observed graph name-list format required')
    names=[];at=8
    for _ in range(count):
        end=blob.find(b'\0',at,min(len(blob),at+1025))
        if end<0:raise ValueError('Truncated or oversized graph resource name')
        names.append(compiled_name(blob[at:end].decode('ascii')));at=end+1
    if len(set(names))!=count:raise ValueError('Unique ordered graph resource names required')
    return names,dict(format_version=version,count=count,names_end=at,opaque_suffix_bytes=len(blob)-at,
        opaque_suffix_sha256=hashlib.sha256(blob[at:]).hexdigest().upper())


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--observation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);ref,native=document(a.observation)
    io.require(native['state']=='observations_collected'and not native['failures']and native['process_exit_code']==0
        and native['owned_process_closed']and native['source_unchanged']and native['runtime_unchanged'],
        'Successful closed native context observation required')
    source=native['demo'];io.require(pin_demo(source['path'])==source,'Exact native demo required')
    mapping=ResourceIndexMap.current();labels={s['actual_paused_console_label']for s in native['samples']}
    state=census(Path(source['path']).read_bytes(),labels);rows=[]
    for sample in native['samples']:
        label=sample['actual_paused_console_label'];assets=state['as_of'][str(label)]['AnimAssetData']['rows']
        graphs=[r for r in assets if r['key']==GRAPH];io.require(len(graphs)==1,'Unique graph asset at actual recorded label required')
        blob=bytes.fromhex(graphs[0]['userdata_hex']);names,layout=graph_resources(blob)
        for actor in sample['actors']:
            context=actor['task_serialization_context'];io.require(context['two_pass_equal'],'Paired native resource context required')
            count=context['resource_vector_candidate']['count'];bits=context['resource_index_bits']
            io.require(count==len(names)and bits==count.bit_length(),'Recorded resource count differs from actual native width')
            matches=[v for v in (2,65539)if mapping.context(v)['resource_count']==count and
                     mapping.context(v)['resource_index_bits']==bits and
                     all(mapping.resource_name(i,v)==name for i,name in enumerate(names))]
            io.require(len(matches)==1,'Every graph resource must agree with one complete observed index map')
            rows.append(dict(label=label,pawn=actor['index'],recipe_version=context['recipe_version'],
                resource_count=count,resource_index_bits=bits,resource_map_context=matches[0],
                asset_table_index=graphs[0]['index'],graph_userdata_bytes=len(blob),
                graph_userdata_sha256=hashlib.sha256(blob).hexdigest().upper(),layout=layout,
                every_ordered_resource_name_matches=True))
    io.require(io.pin(a.observation)==ref and pin_demo(source['path'])==source,'Context inputs changed')
    report=dict(schema='recorded-asset-resource-context-audit.v1',producer=io.pin(__file__),observation=ref,source=source,
        chronology_producer=io.pin(Path(census.__code__.co_filename)),resource_map=mapping.reference,rows=rows,
        recipe_version_alone_selects_table=False,table_userdata_modified=False,conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8',newline='')as f:json.dump(report,f,indent=2);f.write('\n')
    print(json.dumps(dict(report=io.pin(a.out),rows=rows)))
    return 0


if __name__=='__main__':raise SystemExit(main())
