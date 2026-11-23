"""Re-encode supported low2 tasks using explicit resource and mask mappings.

No clip times, task topology, aim values or graph state are generated here.
Unknown task classes and nonzero/large trailing regions remain unsupported.
"""
from .animtask_context_codec_2000943_v1 import decode,encode_fields


def retarget(topology,payload,source_context,mapping,mask_map):
    version = source_context['recipe_version']
    if version not in (2, 65538):
        raise ValueError('Only observed low2 input is admitted')
    source=mapping.context(2)
    # The asset table selects resource-index width independently of the task
    # version. Keep the low2/high0 layout, including its shorter AimCS.
    target=dict(mapping.context(65539),recipe_version=2 if version == 2 else 65539)
    if any(source_context.get(k)!=v for k,v in source.items()):
        raise ValueError('Exact source index dimensions required')
    if set(mask_map)!=set(range(source['mask_count'])) or set(mask_map.values())!=set(range(target['mask_count'])):
        raise ValueError('Complete explicit mask-definition mapping required')
    old=decode(topology,payload,source_context);stream=old['payload']
    if stream['opaque_tail_raw']!=0 or stream['opaque_tail_bits']>8:
        raise ValueError('Unknown trailing data cannot be retargeted')
    fields=[];cursor=0;resources=[];masks=[]
    for field in stream['fields']:
        name,width,value=field['name'],field['width'],field['raw']
        if name.endswith('.sample.resource_index'):
            resource=mapping.resource_name(value,2);index=mapping.clip_index(resource,65539)
            if mapping.resource_name(index,65539)!=resource:
                raise ValueError('Sample resource identity changed')
            resources.append(dict(field=name,name=resource,source_index=value,target_index=index))
            value=index;width=target['resource_index_bits']
        elif '.mask.op'in name and name.endswith('.named_index'):
            masks.append(dict(field=name,source_index=value,target_index=mask_map[value]))
            value=mask_map[value];width=target['mask_index_bits']
        fields.append(dict(name=name,offset=cursor,width=width,raw=value));cursor+=width
    count=(cursor+stream['opaque_tail_bits']+7)//8
    encoded=dict(byte_count=count,fields=fields,consumed_bits=cursor,
                 opaque_tail_bits=count*8-cursor,opaque_tail_raw=0)
    result=encode_fields(encoded);checked=decode(topology,result,target)
    if checked['payload']['fields']!=fields or checked['payload']['opaque_tail_raw']!=0:
        raise ValueError('Full encoded field roundtrip failed')
    return dict(payload=result,context=target,samples=resources,masks=masks,
                retained_zero_suffix_bits=stream['opaque_tail_bits'],
                non_index_fields_preserved=True,topology_preserved=True,
                conversion_qualified=False)
