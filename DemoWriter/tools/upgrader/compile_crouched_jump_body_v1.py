"""Compile a measured crouched direction blend into an existing jump body branch."""

from .animtask_context_codec_2000943_v1 import DEPENDENCIES, decode, encode_fields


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
    if len(crouch_samples) not in (1, 2) or not 0 <= direction_weight <= 255:
        raise ValueError('One or two valid crouch direction samples are required')
    width = context['resource_index_bits']
    phases = {phase for _, phase in crouch_samples}
    if len(phases) != 1 or not all(0 <= phase < 65536 for phase in phases):
        raise ValueError('Crouch samples must share one valid phase')
    stance = [(1, [], ((clip, width), (phase, 16))) for clip, phase in crouch_samples]
    if len(stance) == 2:
        stance.append((7, [0, 1], ((direction_weight, 8), (0, 1))))
    return _insert_stance(decode(topology, payload, context), payload, context, standing_root, stance, crouch_weight)


def compile_body_stance(topology, payload, context, *, standing_root, crouch_resources, crouch_weight):
    """Blend the same airborne direction tree into its crouched clip variants."""
    graph = decode(topology, payload, context)
    tasks = graph['tasks']
    _body_consumer(tasks, standing_root)
    if not 0 < crouch_weight <= 255:
        raise ValueError('Expected an active crouch mix')
    fields = {field['name']: field for field in graph['payload']['fields']}
    resources = {}
    branch = {}
    data = int.from_bytes(payload, 'little')

    def visit(index):
        if index in branch:
            return
        task = tasks[index]
        kind = task['type_id']
        if kind == 1:
            cell = fields[f'task{index}.sample.resource_index']
            target = crouch_resources.get(cell['raw'])
            if type(target) is not int or target == cell['raw']:
                raise ValueError('Distinct crouch resource required for each standing sampler')
            resources[index] = cell, target
        elif kind == 7 and not fields[f'task{index}.blend.has_mask']['raw']:
            for parent in task['dependencies']:
                visit(parent)
        else:
            raise ValueError('Expected only unmasked blends of airborne direction samples')
        branch[index] = len(branch)

    visit(standing_root)
    if any(parent != standing_root and parent in branch
           for task in tasks if task['index'] not in branch for parent in task['dependencies']):
        raise ValueError('A direction branch shared with another body task cannot be replaced')
    if crouch_weight == 255:
        for cell, target in resources.values():
            cell['raw'] = target
        result = encode_fields(graph['payload'])
        decode(topology, result, context)
        return topology, result

    width = context['resource_index_bits']
    stance = []
    for index in branch:
        task = tasks[index]
        if index in resources:
            phase = fields[f'task{index}.sample.normalized_time_raw16']['raw']
            parts = ((resources[index][1], width), (phase, 16))
        else:
            parts = (uncoupled_task_payload(data, task),)
        stance.append((task['type_id'], [branch[dep] for dep in task['dependencies']], parts))
    return _insert_stance(graph, payload, context, standing_root, stance, crouch_weight)


def _body_consumer(tasks, standing_root):
    if not 0 <= standing_root < len(tasks) or tasks[standing_root]['type_id'] not in (1, 7):
        raise ValueError('A standing jump sampler or direction blend is required')
    consumers = [task['index'] for task in tasks if standing_root in task['dependencies']]
    if len(consumers) != 1 or tasks[consumers[0]]['type_id'] not in (7,8):
        raise ValueError('Standing jump must have one verified body blend consumer')
    consumer, = consumers
    if tasks[consumer]['type_id'] == 8 and tasks[consumer]['dependencies'][0] != standing_root:
        raise ValueError('Standing jump must feed the primary body pose')
    return consumer


def _insert_stance(graph, payload, context, standing_root, stance, crouch_weight):
    tasks = graph['tasks']
    consumer = _body_consumer(tasks, standing_root)
    if not 0 < crouch_weight <= 255:
        raise ValueError('Expected an active crouch mix')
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
            base = len(new_tasks)
            for kind, parents, parts in stance:
                crouched = add(kind, [base + parent for parent in parents], *parts)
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
