"""Continue the outgoing rifle locomotion and landing clock into a short re-jump."""

import re

from .animtask_context_codec_2000943_v1 import decode
from .compile_crouched_jump_body_v1 import pack, uncoupled_task_payload


LAND = 'jump_additive_land_rifle'
AIR = re.compile(r'inair_(?:n|ne|e|se|s|sw|w|nw|stand)_rifle')
START = re.compile(r'jump_(?:n|ne|e|se|s|sw|w|nw|stand)_rifle')
GROUND = re.compile(r'(?:(?:walk|run)_(?:n|ne|e|se|s|sw|w|nw)|idle)_rifle')
PLANTED = 'animation/anims/world/rifle/_default_rifle/planted_start_n_rifle.vnmclip_c'


def task_samples(graph, fields, mapping, version):
    return {
        t['index']:mapping.resource_name(fields[f"task{t['index']}.sample.resource_index"]['raw'],
                                          version).rsplit('/',1)[-1].removesuffix('.vnmclip_c')
        for t in graph['tasks'] if t['type_id']==1
    }


def rebuild(graph, payload, context, redirect, overrides):
    """Encode reachable nodes after a bounded task substitution."""
    original = graph['tasks']
    data = int.from_bytes(payload,'little')
    live = {}

    def trace(index):
        active = redirect.get(index,index)
        if active in live:
            return
        task = original[active]
        kind,deps,parts = overrides.get(active,(task['type_id'],task['dependencies'],
                                               (uncoupled_task_payload(data,task),)))
        live[active] = kind,deps,parts
        for d in deps:
            trace(d)

    trace(len(original)-1)
    if not set(overrides)<=live.keys():
        raise ValueError('Replacement must belong to the published task graph')
    indexes = {old:new for new,old in enumerate(sorted(live))}
    count_bits = graph['topology']['fields'][0]['raw']
    topology = [(count_bits,4),(len(live),count_bits)]
    fields = [(data&0xffffffff,32)]
    for index in sorted(live):
        kind,deps,parts = live[index]
        topology.extend(((kind,5),*((indexes[redirect.get(d,d)],count_bits) for d in deps)))
        fields.extend(parts)
    stream = graph['payload']
    fields.append((stream['opaque_tail_raw'],stream['opaque_tail_bits']))
    result = pack(topology),pack(fields)
    checked = decode(*result,context)
    output = int.from_bytes(result[1],'little')
    if checked['payload']['opaque_tail_raw']!=stream['opaque_tail_raw']:
        raise ValueError('Locomotion edit changed the opaque suffix')
    for old,new in indexes.items():
        if old not in overrides and uncoupled_task_payload(data,original[old])!=uncoupled_task_payload(output,checked['tasks'][new]):
            raise ValueError('Locomotion edit changed an unrelated task field')
    return result


def plant_ground_motion(topology, payload, context, mapping, *, phase, grounded):
    """Replace the live locomotion under the landing or re-jump blend."""
    graph = decode(topology,payload,context)
    tasks = graph['tasks']
    fields = {f['name']:f for f in graph['payload']['fields']}
    version = context['recipe_version']
    samples = task_samples(graph,fields,mapping,version)

    def blend(index, kind, mask):
        if tasks[index]['type_id']!=kind or fields[f'task{index}.blend.has_mask']['raw']!=mask:
            raise ValueError('Unexpected plant body blend')
        return tasks[index]['dependencies']

    def ground_leaves(index):
        if index in samples:
            return bool(GROUND.fullmatch(samples[index]))
        return all(ground_leaves(d) for d in blend(index,7,0))

    if [(t['type_id'],t['dependencies']) for t in tasks[-2:]] != [(14,[len(tasks)-3]),(5,[len(tasks)-2])]:
        raise ValueError('Expected current aim and weapon snap suffix')
    upper,_ = blend(len(tasks)-3,8,0)
    body,_ = blend(upper,8,1)
    left,right = blend(body,7,0)
    ground = right if grounded else left
    if not ground_leaves(ground) or ground_leaves(right if ground==left else left):
        raise ValueError('Expected a grounded locomotion operand beside an air pose')
    if not 0 < phase < 65536:
        raise ValueError('Expected a normalized plant clock')
    parts = ((mapping.clip_index(PLANTED,version),context['resource_index_bits']),(phase,16))
    return rebuild(graph,payload,context,{}, {ground:(1,(),parts)})


def continue_landing(topology, payload, context, mapping, *, phase, first_jump_label):
    """Drop the expired first-flight input at takeoff and keep the contact clock.

    The calling timeline verifies contact, continuous equipment, and that the
    native landing-to-jump blend still reads the prior landing additive.
    """
    graph = decode(topology,payload,context)
    tasks = graph['tasks']
    version = context['recipe_version']
    fields = {f['name']:f for f in graph['payload']['fields']}
    samples = task_samples(graph,fields,mapping,version)
    land, = (index for index,name in samples.items() if name==LAND)
    clock = fields[f'task{land}.sample.normalized_time_raw16']
    if not 0 < phase < clock['raw'] or not 1616 <= clock['raw']-phase <= 1618:
        raise ValueError('Original landing clock must be exactly one label ahead')
    if [(t['type_id'],t['dependencies']) for t in tasks[-2:]] != [(14,[len(tasks)-3]),(5,[len(tasks)-2])]:
        raise ValueError('Expected the original target aim and weapon snap suffix')

    def blend_children(index, *, kind=7, mask=0):
        task = tasks[index]
        if task['type_id']!=kind or fields[f'task{index}.blend.has_mask']['raw']!=mask:
            raise ValueError('Unsupported short re-jump blend')
        return task['dependencies']

    def leaves(index):
        if index in samples:
            return {samples[index]}
        return set().union(*(leaves(child) for child in blend_children(index)))

    upper,additive = blend_children(len(tasks)-3,kind=8)
    outgoing_additive,incoming_additive = blend_children(additive)
    if (LAND not in leaves(outgoing_additive) or LAND in leaves(incoming_additive) or
            not all(name.startswith('jump_additive_') for name in leaves(additive))):
        raise ValueError('Landing must be the outgoing additive from the previous contact')

    redirect = {}
    if first_jump_label:
        body,_ = blend_children(upper,kind=8,mask=1)
        previous,new_jump = blend_children(body)
        expired,ground = blend_children(previous)
        for branch,matcher in ((expired,AIR),(ground,GROUND),(new_jump,START)):
            clips = leaves(branch)
            if not clips or not all(matcher.fullmatch(name) for name in clips):
                raise ValueError('Expected the stale first-flight branch ahead of real ground locomotion')
        redirect[previous] = ground

    task = tasks[land]
    value,width = uncoupled_task_payload(int.from_bytes(payload,'little'),task)
    offset = clock['offset']-task['payload_start']
    value = (value & ~(0xffff<<offset)) | (phase<<offset)
    return rebuild(graph,payload,context,redirect,{land:(1,(),((value,width),))})
