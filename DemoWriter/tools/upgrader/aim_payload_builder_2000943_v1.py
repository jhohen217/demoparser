"""Build high1 Aim fields while preserving the source task graph and values.

Resource indices retain their observed low16 context. This does not remap
clips or synthesize other tasks. Cache IDs0..63 require prior continuous Aim
execution: a structurally valid isolated draw can consume a reference pose.
The caller must separately qualify that history, seeks, seams and poses.
"""
from .animtask_context_codec_2000943_v1 import decode,encode_fields


EXTRA=(('member8c.raw8',8),('member90.raw8',8),('member95.raw3',3),
       ('member96.raw5',5),('member70.raw6',6),('member94.raw1',1))


def build(topology,payload,context,values):
    original=decode(topology,payload,context)
    aims=[t for t in original['tasks']if t['type_id']==14]
    if len(aims)!=1:raise ValueError('One explicit Aim task required')
    if type(values)is not dict or not all(name in values for name,width in EXTRA):
        raise ValueError('All high1 Aim fields including explicit cache ID required')
    prefix=f"task{aims[0]['index']}.aim."
    widths={f['name'][len(prefix):]:f['width']for f in original['payload']['fields']if f['name'].startswith(prefix)}
    widths.update(EXTRA)
    for name,value in values.items():
        if name not in widths or type(value)is not int or not 0<=value<1<<widths[name]:
            raise ValueError('Aim value outside its known field width: '+str(name))
    target_context=dict(context,recipe_version=context['recipe_version']|0x10000)
    inserting=context['recipe_version']>>16==0
    fields=[];cursor=0
    def append(name,width,value):
        nonlocal cursor
        fields.append(dict(name=name,width=width,raw=value,offset=cursor));cursor+=width
    for field in original['payload']['fields']:
        name=field['name'];suffix=name[len(prefix):]if name.startswith(prefix)else None
        append(name,field['width'],values.get(suffix,field['raw']))
        if inserting and suffix=='member98.raw5':
            for suffix,width in EXTRA:append(prefix+suffix,width,values[suffix])
    old=original['payload'];byte_count=old['byte_count']+(4 if inserting else 0)
    stream=dict(byte_count=byte_count,fields=fields,consumed_bits=cursor,
                opaque_tail_bits=byte_count*8-cursor,opaque_tail_raw=old['opaque_tail_raw'])
    result=encode_fields(stream);checked=decode(topology,result,target_context)
    actual={f['name']:f['raw']for f in checked['payload']['fields']}
    if any(actual[f['name']]!=f['raw']for f in old['fields']
           if not(f['name'].startswith(prefix)and f['name'][len(prefix):]in values)):
        raise ValueError('Non-target task field changed during Aim build')
    if checked['payload']['opaque_tail_raw']!=old['opaque_tail_raw']:
        raise ValueError('Opaque task suffix changed during Aim build')
    return dict(payload=result,context=target_context,consumed_bits=cursor,
                opaque_suffix_preserved=True,non_target_fields_preserved=True,
                persistent_cache_history_required=True,conversion_qualified=False)
