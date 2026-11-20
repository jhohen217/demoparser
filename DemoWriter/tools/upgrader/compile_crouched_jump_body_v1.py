"""Compile a measured crouched direction blend into an existing jump body branch."""

from .animtask_context_codec_2000943_v1 import DEPENDENCIES, decode


def pack(parts):
    """Pack least-significant-bit-first fields and pad the final byte with zero."""
    value, offset = 0, 0
    for raw, width in parts:
        if not 0 <= raw < (1 << width):
            raise ValueError('Field does not fit its declared width')
        value |= raw << offset
        offset += width
    return value.to_bytes((offset+7)//8, 'little')


def uncoupled_task_payload(data, task):
    start, end = (task[name] for name in ('payload_start', 'payload_end'))
    width = end-start
    return (data >> start) & ((1 << width)-1), width


def compile_body_blend(topology, payload, context, *, standing_root, crouch_samples, direction_weight, crouch_weight):
    """Add crouch clips beside the standing branch and keep unrelated task fields exact.

    Input resource indices, phase, and weights come from the caller's source motion
    and native controls. This function compiles a recipe only.
    """
    graph = decode(topology, payload, context)
    tasks = graph['tasks']
    if (not 0 <= standing_root < len(tasks) or tasks[standing_root]['type_id'] not in (1, 7)
            or len(crouch_samples) not in (1, 2)):
        raise ValueError('A standing branch and one or two crouched direction samples are required')
    consumers = [task['index'] for task in tasks if standing_root in task['dependencies']]
    if len(consumers) != 1 or tasks[consumers[0]]['type_id'] not in (7,8):
        raise ValueError('Standing jump must have one verified body blend consumer')
    consumer, = consumers
    if tasks[consumer]['type_id'] == 8 and tasks[consumer]['dependencies'][0] != standing_root:
        raise ValueError('Standing jump must feed the primary body pose')
    if not 0 < crouch_weight < 255 or not 0 <= direction_weight <= 255:
        raise ValueError('Expected an active partial crouch mix')

    width = context['resource_index_bits']
    phases = {phase for _,phase in crouch_samples}
    if len(phases) != 1 or not all(0 <= phase < 65536 for phase in phases):
        raise ValueError('Crouch samples must share one valid phase')
    data = int.from_bytes(payload, 'little')
    new_tasks = []
    payload_parts = [(data & 0xffffffff, 32)]
    old_to_new = {}

    def add(kind, deps, *parts):
        index = len(new_tasks)
        if len(deps) != DEPENDENCIES[kind] or any(not 0 <= dep < index for dep in deps):
            raise ValueError('Invalid recipe dependency')
        new_tasks.append((kind, deps))
        payload_parts.extend(parts)
        return index

    for task in tasks:
        i = task['index']
        deps = [old_to_new[dep] for dep in task['dependencies']]
        if i == consumer:
            sources = [add(1, [], (clip,width), (phase,16)) for clip,phase in crouch_samples]
            crouched = (add(7, sources, (direction_weight,8), (0,1)) if len(sources) == 2 else sources[0])
            mixed = add(7, [old_to_new[standing_root],crouched], (crouch_weight,8), (0,1))
            deps = [mixed if dep == standing_root else new for dep,new in zip(task['dependencies'],deps,strict=True)]
        old_to_new[i] = add(task['type_id'],deps,uncoupled_task_payload(data,task))

    count_width = max(graph['topology']['fields'][0]['raw'], len(new_tasks).bit_length())
    if count_width > 6:
        raise ValueError('Crouched body blend exceeds the supported task count')
    topology_parts = [(count_width, 4), (len(new_tasks), count_width)]
    for kind, deps in new_tasks:
        topology_parts.extend([(kind,5), *((dep,count_width) for dep in deps)])
    original_payload = graph['payload']
    payload_parts.append((original_payload['opaque_tail_raw'], original_payload['opaque_tail_bits']))
    output_topology, output_payload = pack(topology_parts),pack(payload_parts)
    rebuilt = decode(output_topology,output_payload,context)
    if len(output_payload) > 512 or rebuilt['payload']['opaque_tail_raw'] != original_payload['opaque_tail_raw']:
        raise ValueError('Crouched body blend exceeds vector limits or changed the opaque suffix')
    output_data = int.from_bytes(output_payload,'little')
    for i, j in old_to_new.items():
        old, new = tasks[i],rebuilt['tasks'][j]
        if old['type_id'] != new['type_id'] or uncoupled_task_payload(data,old) != uncoupled_task_payload(output_data,new):
            raise ValueError('An existing task changed during the crouch addition')
    return output_topology, output_payload
