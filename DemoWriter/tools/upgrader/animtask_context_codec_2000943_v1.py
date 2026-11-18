"""Structural task fields for explicitly observed current-client contexts.

The observed classes are sampled, blended, aimed and snapped. Unknown tasks
refuse decoding. Native context supplies resource and mask widths. AimCS adds
31 bits when its high16 version is1, as shown by the installed deserializer.
Versions2,65538 and65539 have bound native context observations. Acceptance of
the65538 diagnostic does not establish correct animation or conversion.
Opaque trailing bits are preserved verbatim, not interpreted or synthesized.
This codec alone does not qualify task meaning, original poses or conversion.
"""

DEPENDENCIES={0:1,1:0,3:0,5:1,6:0,7:2,8:2,10:2,13:0,14:1}


class Reader:
    def __init__(self,data):
        if type(data)is not bytes or not 0<len(data)<=4096:raise ValueError('Bounded nonempty task bytes required')
        self.data=data;self.at=0;self.fields=[]

    def take(self,name,width):
        if type(width)is not int or width<1 or self.at+width>len(self.data)*8:
            raise ValueError('Truncated or invalid task field: '+name)
        raw=sum(((self.data[(self.at+i)//8]>>((self.at+i)%8))&1)<<i for i in range(width))
        self.fields.append(dict(name=name,offset=self.at,width=width,raw=raw));self.at+=width
        return raw

    def finish(self):
        remaining=len(self.data)*8-self.at
        tail=sum(((self.data[(self.at+i)//8]>>((self.at+i)%8))&1)<<i for i in range(remaining))
        return dict(byte_count=len(self.data),fields=self.fields,consumed_bits=self.at,
                    opaque_tail_bits=remaining,opaque_tail_raw=tail)


def encode_fields(stream):
    count=stream['byte_count']
    if type(count)is not int or not 1<=count<=4096:raise ValueError('Bounded encoded stream required')
    blob=bytearray(count);at=0
    def put(value,width):
        nonlocal at
        if (type(width)is not int or width<0 or type(value)is not int or value<0
            or value>=1<<width or at+width>count*8):raise ValueError('Encoded task field outside its exact width')
        for i in range(width):blob[(at+i)//8]|=((value>>i)&1)<<((at+i)%8)
        at+=width
    for field in stream['fields']:
        if field['offset']!=at or field['width']<1:raise ValueError('Contiguous task fields required')
        put(field['raw'],field['width'])
    if at!=stream['consumed_bits']:raise ValueError('Task field boundary differs')
    put(stream['opaque_tail_raw'],stream['opaque_tail_bits'])
    if at!=count*8:raise ValueError('Whole-vector tail coverage required')
    return bytes(blob)


def decode(topology,payload,context):
    resource_bits=context['resource_index_bits'];mask_bits=context['mask_index_bits']
    version=context['recipe_version']
    if (type(version)is not int or version not in(2,65538,65539)
        or type(resource_bits)is not int or not 1<=resource_bits<=16
        or type(mask_bits)is not int or not 1<=mask_bits<=16):
        raise ValueError('Explicit supported task version and observed context widths required')
    high=(version>>16)&0xffff
    for name,width in(('resource_count',resource_bits),('mask_count',mask_bits)):
        if name in context and(type(context[name])is not int or not 1<=context[name]<(1<<width)):
            raise ValueError('Context table count outside its declared width')
    t=Reader(topology);count_bits=t.take('count_bits',4)
    if not 1<=count_bits<=6:raise ValueError('Task-count width outside supported grammar')
    count=t.take('task_count',count_bits)
    if not count:raise ValueError('Nonempty task list required')
    tasks=[]
    for i in range(count):
        kind=t.take(f'task{i}.type',5)
        if kind not in DEPENDENCIES:raise ValueError('Unsupported task class: '+str(kind))
        deps=[t.take(f'task{i}.dependency{j}',count_bits)for j in range(DEPENDENCIES[kind])]
        if any(d>=i for d in deps):raise ValueError('Task dependencies must precede their consumer')
        tasks.append(dict(index=i,type_id=kind,dependencies=deps))
    topo=t.finish()
    if topo['opaque_tail_bits']>=8:raise ValueError('Unexpected whole-byte topology suffix')
    p=Reader(payload);p.take('header',32)
    for task in tasks:
        i=task['index'];kind=task['type_id'];start=p.at
        def take(name,width):return p.take(f'task{i}.'+name,width)
        if kind in (0,6):
            # Bound native registry: cached-pose write/read share a six-bit
            # ID reader. The reader also sets task+0x71 internally (no wire bit).
            take('cached_pose.cache_id_raw6',6)
        elif kind==1:
            index=take('sample.resource_index',resource_bits)
            if 'resource_count'in context and not index<context['resource_count']:
                raise ValueError('Sample resource index exceeds supplied context table')
            take('sample.normalized_time_raw16',16)
        elif kind in(7,8,10):
            take('blend.weight_raw8',8)
            if take('blend.has_mask',1):
                n=take('mask.count',5);width=n.bit_length()
                for j in range(n):
                    prefix=f'mask.op{j}.';op=take(prefix+'kind',3)
                    if op==0:
                        index=take(prefix+'named_index',mask_bits)
                        if 'mask_count'in context and not index<context['mask_count']:
                            raise ValueError('Named mask exceeds supplied context table')
                    elif op==1:take(prefix+'weight_raw8',8)
                    elif op in(2,3,4):
                        take(prefix+'operand0',width)
                        if op in(2,4):take(prefix+'operand1',width)
                        if op in(2,3):take(prefix+'weight_raw8',8)
                    else:raise ValueError('Unsupported mask operation: '+str(op))
        elif kind==14:
            # Names refer to task member offsets, not inferred graph semantics.
            for offset,width in((0x74,16),(0x78,16),(0x80,8),(0x84,8),(0x88,8),(0x7c,8),(0x97,3),(0x98,5)):
                take(f'aim.member{offset:x}.raw{width}',width)
            if high==1:
                for offset,width in((0x8c,8),(0x90,8),(0x95,3),(0x96,5),(0x70,6),(0x94,1)):
                    take(f'aim.member{offset:x}.raw{width}',width)
        elif kind==5:take('snap.raw2',2)
        task.update(payload_start=start,payload_end=p.at)
    result=dict(context=dict(context),tasks=tasks,topology=topo,payload=p.finish(),
        opaque_tail_semantics_qualified=False,task_semantics_qualified=False,conversion_qualified=False)
    if encode_fields(topo)!=topology or encode_fields(result['payload'])!=payload:
        raise ValueError('Exact full-stream reconstruction failed')
    return result
