"""Rebuild the outgoing idle stance during a verified weapon crossfade."""

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .compile_crouched_jump_body_v1 import compile_body_stance


def compile_outgoing_idle_stance(topology, payload, context, *, standing, crouched, incoming, weight):
    """Add the standing idle under the outgoing side of the existing crossfade."""
    resources = {standing, crouched, incoming}
    if len(resources) != 3 or any(type(i) is not int or not 0 <= i < context['resource_count']
                                  for i in resources):
        raise ValueError('Three distinct, bound idle resources are required')
    if type(weight) is not int or not 0 < weight < 255:
        raise ValueError('This transition requires a partial crouch weight')

    graph = decode(topology, payload, context)
    fields = {f['name']: f for f in graph['payload']['fields']}
    samplers = {task['index']: fields[f"task{task['index']}.sample.resource_index"]
                for task in graph['tasks'] if task['type_id'] == 1}
    matches = [task for task in graph['tasks'] if task['type_id'] == 7
               and all(i in samplers for i in task['dependencies'])
               and [samplers[i]['raw'] for i in task['dependencies']] == [crouched, incoming]]
    if len(matches) != 1:
        raise ValueError('Expected one outgoing-crouched to incoming-idle crossfade')
    node, = matches
    prefix = f"task{node['index']}.blend."
    if fields[prefix + 'has_mask']['raw'] or not 0 < fields[prefix + 'weight_raw8']['raw'] < 255:
        raise ValueError('Expected an active unmasked weapon crossfade')
    if any(fields[f'task{i}.sample.normalized_time_raw16']['raw'] != 0 for i in node['dependencies']):
        raise ValueError('This transition requires the verified zero-phase idle samples')

    outgoing = node['dependencies'][0]
    samplers[outgoing]['raw'] = standing
    return compile_body_stance(topology, encode_fields(graph['payload']), context,
        standing_root=outgoing, crouch_resources={standing: crouched}, crouch_weight=weight)
