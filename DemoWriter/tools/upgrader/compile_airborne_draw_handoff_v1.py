"""Compile a rifle in-air draw exit from measured clip clocks and source intent."""

from dataclasses import dataclass
from fractions import Fraction

from .animtask_context_codec_2000943_v1 import decode
from .compile_crouched_jump_body_v1 import pack, uncoupled_task_payload


@dataclass(frozen=True)
class AirborneBlend:
    outgoing_standing: int
    outgoing_crouched: int
    incoming: int
    incoming_weight: int


@dataclass(frozen=True)
class LandingBlend:
    weight: int
    additive_phase: int


def draw_exit_label(weapon_states, first):
    """Find the first active label in the verified 11→50 draw-exit cohort."""
    edges = [tick for tick in sorted(weapon_states) if weapon_states.get(tick-1)==11 and weapon_states[tick]==50]
    if edges != [first] or any(state!=50 for tick,state in weapon_states.items() if tick>=first):
        raise ValueError('A single verified draw-to-idle edge must begin the handoff')
    return edges[0]


def phase(age):
    """AG2 normalized jump-start clock at the observed 64 Hz rate."""
    if not 1 <= age <= 38:
        raise ValueError('Jump-start age is outside the observed unclamped range')
    return round(Fraction(5120*age,3))


def compile_handoff(topology, payload, context, mapping, *, direction, motion, crouch_weight,
                    draw_weight, draw_clock, age, release_weight=None, landing=None, direction_trees=None):
    """Build the air body and action layers and preserve the frame's aim/snap bytes.

    The handoff starts one label after takeoff in this observed profile. Motion
    supplies calibrated in-air clocks. Age starts at one on the gameplay exit.
    Stance, direction, and the draw clock come from the target timeline.
    """
    graph = decode(topology,payload,context)
    tasks = graph['tasks']
    version = context['recipe_version']
    width = context['resource_index_bits']
    masks = context['mask_index_bits']
    if not 1 <= age <= 38 or not 0 <= direction <= 255 or not 0 < crouch_weight <= 255:
        raise ValueError('Unsupported in-air handoff inputs')
    if not 0 <= draw_weight <= 255 or bool(draw_weight) != (draw_clock is not None):
        raise ValueError('An active draw needs an explicit sampler clock')
    if release_weight is not None and (draw_weight or not 0 < release_weight <= 255 or crouch_weight==255 or landing):
        raise ValueError('Release requires a completed draw and a partial stance')
    if not all(0<=time<=65535 for time in (motion.outgoing_standing,motion.outgoing_crouched,motion.incoming)):
        raise ValueError('In-air phase outside the normalized clock')
    if not 0 <= motion.incoming_weight <= 255 or (landing and (draw_weight or not 0<landing.weight<=255)):
        raise ValueError('Invalid in-air or landing mix')
    if [(t['type_id'],t['dependencies']) for t in tasks[-2:]] != [(14,[len(tasks)-3]),(5,[len(tasks)-2])]:
        raise ValueError('Expected the original target aim and weapon snap suffix')
    fields = {f['name']:f['raw'] for f in graph['payload']['fields']}
    originals = {}
    for t in tasks:
        if t['type_id'] not in (8,10):
            continue
        prefix = f"task{t['index']}."
        if not fields[prefix+'blend.has_mask']:
            continue
        mask = {name[len(prefix):]:value for name,value in fields.items() if name.startswith(prefix+'mask.')}
        if mask!={'mask.count':1,'mask.op0.kind':0,'mask.op0.named_index':0} or t['type_id'] in originals:
            raise ValueError('Expected the original single upper-body mask per overlay')
        originals[t['type_id']] = t
    if 8 not in originals or (draw_weight and 10 not in originals):
        raise ValueError('Missing the original AWP upper-body mask')

    new_tasks = []
    data = int.from_bytes(payload,'little')
    parts = [(data&0xffffffff,32)]

    def add(kind, deps, payload_parts):
        new_tasks.append((kind,deps))
        parts.extend(payload_parts)
        return len(new_tasks)-1

    def sample(clip, time):
        return add(1,(),((mapping.clip_index(clip,version),width),(time,16)))

    def blend(left, right, weight, kind=7, mask=None):
        encoded = [(weight,8),(int(mask is not None),1)]
        if mask is not None:
            encoded.extend(((1,5),(0,3),(mask,masks)))
        return add(kind,(left,right),encoded)

    def copy_branch(index):
        task = tasks[index]
        prefix = f'task{index}.'
        if task['type_id']==1:
            name = mapping.resource_name(fields[prefix+'sample.resource_index'],version).rsplit('/',1)[-1]
            if not name.startswith(('run_','walk_','planted_start_')) or not name.endswith('_rifle.vnmclip_c'):
                raise ValueError('Landing must retain a verified rifle locomotion branch')
        elif task['type_id']!=7 or fields[prefix+'blend.has_mask']:
            raise ValueError('Landing locomotion requires unmasked direction blends')
        return add(task['type_id'],tuple(copy_branch(parent) for parent in task['dependencies']),
                   (uncoupled_task_payload(data,task),))

    rifle = 'animation/anims/world/rifle/_default_rifle/'
    awp = 'animation/anims/world/rifle/rifle_awp/'
    additive = 'animation/anims/world/shared/'

    def layer(path, name, time):
        return sample(path+name+'.vnmclip_c',time)

    def air_direction(stance, time):
        if direction_trees is not None:
            def compose(tree):
                if isinstance(tree,str):
                    return layer(rifle,f'inair_{stance}{tree}_rifle',time)
                left,right,weight = tree
                return blend(compose(left),compose(right),weight)
            return compose(direction_trees[int(bool(stance))])
        north = layer(rifle,f'inair_{stance}n_rifle',time)
        east = layer(rifle,f'inair_{stance}e_rifle',time)
        return blend(north,east,direction)

    def stance_pose(standing_time, crouched_time):
        if crouch_weight == 255:
            return air_direction('crouch_',crouched_time)
        stand = air_direction('',standing_time)
        crouch = air_direction('crouch_',crouched_time)
        return blend(stand,crouch,crouch_weight)

    if motion.incoming_weight < 255:
        outgoing = stance_pose(motion.outgoing_standing,motion.outgoing_crouched)
        body = blend(outgoing,stance_pose(motion.incoming,motion.incoming),motion.incoming_weight)
    else:
        body = stance_pose(motion.incoming,motion.incoming)
    if landing:
        original_body = tasks[originals[8]['dependencies'][0]]
        prefix = f"task{original_body['index']}."
        if original_body['type_id']!=7 or fields[prefix+'blend.has_mask'] or tasks[-3]['type_id']!=8:
            raise ValueError('Expected the original air-to-ground and landing additive layers')
        contact = original_body['dependencies'][1]
        body = blend(body,copy_branch(contact),landing.weight)
    if crouch_weight == 255:
        idle = layer(awp,'idle_crouch_awp',0)
    else:
        idle = blend(layer(awp,'idle_awp',0),layer(awp,'idle_crouch_awp',0),crouch_weight)
    upper = blend(body,idle,255,8,0)
    if draw_weight:
        upper = blend(upper,layer(awp,'draw_crouch_awp',draw_clock),draw_weight,10,0)

    rifle_time = phase(age)
    if landing:
        old_additive = tasks[-3]['dependencies'][1]
        prefix = f'task{old_additive}.sample.'
        resource = fields.get(prefix+'resource_index')
        expected = additive+'jump_additive_land_rifle.vnmclip_c'
        if resource is None or mapping.resource_name(resource,version)!=expected:
            raise ValueError('Target landing additive must use the observed rifle clip')
        jump_start = sample(expected,landing.additive_phase)
    elif release_weight is not None:
        crouched = layer(additive,'jump_additive_crouch_start_rifle',rifle_time)
        standing = layer(additive,'jump_additive_start_rifle',rifle_time)
        jump_start = blend(crouched,standing,release_weight)
    elif crouch_weight < 255:
        outgoing = layer(additive,'jump_additive_start',phase(max(2,age)))
        incoming = layer(additive,'jump_additive_start_rifle',rifle_time)
        standing = blend(outgoing,incoming,crouch_weight)
        crouched = layer(additive,'jump_additive_crouch_start_rifle',rifle_time)
        jump_start = blend(standing,crouched,crouch_weight)
    else:
        jump_start = layer(additive,'jump_additive_crouch_start_rifle',rifle_time)
    combined = blend(upper,jump_start,min(255,round(Fraction(1275*(age+1),64))),8)
    aim = add(14,(combined,),(uncoupled_task_payload(data,tasks[-2]),))
    add(5,(aim,),(uncoupled_task_payload(data,tasks[-1]),))

    count_bits = max(graph['topology']['fields'][0]['raw'],len(new_tasks).bit_length())
    top = [(count_bits,4),(len(new_tasks),count_bits)]
    for kind,deps in new_tasks:
        top.extend(((kind,5),*((dep,count_bits) for dep in deps)))
    old = graph['payload']
    parts.append((old['opaque_tail_raw'],old['opaque_tail_bits']))
    topology_out, payload_out = pack(top),pack(parts)
    check = decode(topology_out,payload_out,context)
    raw = int.from_bytes(payload_out,'little')
    if (len(payload_out)>512 or check['payload']['opaque_tail_raw']!=old['opaque_tail_raw']
            or any(uncoupled_task_payload(raw,new)!=uncoupled_task_payload(data,prior)
                   for new,prior in zip(check['tasks'][-2:],tasks[-2:],strict=True))):
        raise ValueError('Handoff changed original aim, snap, or opaque payload bits')
    return topology_out,payload_out
