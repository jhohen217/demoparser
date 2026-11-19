"""Cold-decode the complete retained recipes from the body-angle experiment.

Use the explicitly bound low2 native context, preserve all opaque suffixes,
and distinguish sample indices/times, blend fields and Aim changes. Resource
names describe the current low2 index map; native pose correctness is separate.
"""
import argparse
import collections
import json
from pathlib import Path
from .current_capture_2000938 import destination_dockcase_v1 as io
from .animtask_context_codec_2000943_v1 import decode,encode_fields
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import ResourceIndexMap

def typed(value,kind):
    io.require(value.startswith(kind+'(')and value.endswith(')'),'Exact typed '+kind+' required')
    return json.loads(value[len(kind)+1:-1])

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument('--comparison',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv);ref,comparison=document(a.comparison)
    io.require(a.out.is_absolute()and a.out.is_relative_to(io.SCRATCH)and not a.out.exists(),'Fresh Dockcase report required')
    io.ordinary_path(a.out.parent,(io.SCRATCH,))
    io.require(comparison['schema']=='external-body-angle-dependency.v1'and comparison['other_resident_input_fields_unchanged']
        and comparison['events_unchanged']and comparison['original_source_unchanged'],'Complete body-only causal input audit required')
    mapping=ResourceIndexMap.current();context=dict(mapping.context(2),recipe_version=2)
    rows=[];counts=collections.Counter();sample_labels=[];aim_labels=[];blend_labels=[]
    for row in comparison['complete_resident_recipe_fields']:
        parsed={};blobs={};topologies={};headers={}
        for role in ('baseline','rotated_body'):
            fields={tuple(r['path']):r['value']for r in row[role]}
            io.require(len(fields)==len(row[role]),'Unique recipe fields required')
            slot=typed(fields[9,34],'U32');version=typed(fields[9,35],'I32')
            io.require(version==2,'Only explicitly observed low2 context allowed')
            size=typed(fields[9,33],'U32');io.require(4<=size<=512,'Bounded complete recipe required')
            topology=bytes(typed(fields[9,32,slot,0],'Binary'))
            payload=bytes(typed(fields[9,33,i],'U32')for i in range(size))
            value=decode(topology,payload,context)
            io.require(encode_fields(value['topology'])==topology and encode_fields(value['payload'])==payload,
                'Exact topology/full-vector reconstruction required')
            parsed[role]=value;blobs[role]=payload.hex().upper();topologies[role]=topology.hex().upper()
            headers[role]=dict(active_slot=slot,version=version,byte_count=size)
        left,right=parsed['baseline'],parsed['rotated_body']
        io.require(left['tasks']==right['tasks']and topologies['baseline']==topologies['rotated_body'],
            'Task topology or field boundary changed; cannot align scalars')
        io.require(headers['baseline']==headers['rotated_body'],'Recipe header/width differs')
        changes=[]
        for x,y in zip(left['payload']['fields'],right['payload']['fields']):
            io.require({k:v for k,v in x.items()if k!='raw'}=={k:v for k,v in y.items()if k!='raw'},'Field alignment differs')
            if x['raw']==y['raw']:continue
            name=x['name'];category='sample_index'if name.endswith('.sample.resource_index')else'sample_time'if '.sample.'in name else'blend'if '.blend.'in name else'aim'if '.aim.'in name else'other'
            counts[category]+=1;change=dict(field=name,offset=x['offset'],width=x['width'],before=x['raw'],after=y['raw'],category=category)
            if category=='sample_index':
                change.update(before_resource=mapping.resource_name(x['raw'],2),after_resource=mapping.resource_name(y['raw'],2))
            changes.append(change)
        io.require(len(left['payload']['fields'])==len(right['payload']['fields']),'Payload field count changed')
        suffix_same=all(left['payload'][k]==right['payload'][k]for k in('opaque_tail_bits','opaque_tail_raw'))
        if any(c['category']=='sample_index'for c in changes):sample_labels.append(row['tick'])
        if any(c['category']=='aim'for c in changes):aim_labels.append(row['tick'])
        if any(c['category']=='blend'for c in changes):blend_labels.append(row['tick'])
        rows.append(dict(tick=row['tick'],header=headers['baseline'],topology_hex=topologies['baseline'],payload_hex=blobs,
            tasks=left['tasks'],payload_fields_before=left['payload']['fields'],payload_fields_after=right['payload']['fields'],
            changes=changes,opaque_tail_preserved=suffix_same,opaque_tail_bits=left['payload']['opaque_tail_bits'],
            opaque_tail_before=left['payload']['opaque_tail_raw'],opaque_tail_after=right['payload']['opaque_tail_raw']))
    io.require([r['tick']for r in rows]==comparison['check_labels'],'Complete declared label set required')
    io.require(all(r['opaque_tail_preserved']for r in rows),'Counterfactual changed opaque task suffix')
    io.require(io.pin(a.comparison)==ref,'Comparison changed during audit')
    result=dict(schema='external-body-angle-task-changes.v1',producer=io.pin(__file__),comparison=ref,
        codec=io.pin(Path(__file__).with_name('animtask_context_codec_2000943_v1.py')),context=context,current_index_map=mapping.reference,
        rows=rows,task_field_change_counts=dict(counts),sample_index_changed_labels=sample_labels,
        aim_changed_labels=aim_labels,blend_changed_labels=blend_labels,full_vectors_round_trip=True,
        all_opaque_suffixes_preserved=True,scope='Counterfactual same-input conversion; native low2 map names, not native generation or pose qualification',
        production_repair=False,conversion_qualified=False,promoted=False)
    with a.out.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(dict(report=io.pin(a.out),changes=dict(counts),sample_changed_label_count=len(sample_labels),
        aim_changed_label_count=len(aim_labels),blend_changed_label_count=len(blend_labels))))

if __name__=='__main__':main()
