"""Carry a completed outgoing draw through a compatible upper-body handoff."""

from .animtask_context_codec_2000943_v1 import decode
from .compile_crouched_jump_body_v1 import pack, uncoupled_task_payload


SOURCE_TASKS = ((1, []), (1, []), (1, []), (7, [1, 2]), (8, [0, 3]),
                (1, []), (1, []), (7, [5, 6]), (10, [4, 7]), (14, [8]), (5, [9]))
HANDOFF_TASKS = ((1, []), (1, []), (1, []), (7, [1, 2]), (8, [0, 3]),
                 (1, []), (1, []), (1, []), (7, [6, 7]), (7, [5, 8]),
                 (10, [4, 9]), (14, [10]), (5, [11]))
RETAINED_TASKS = ((0, 0), (1, 1), (2, 2), (3, 3), (4, 4), (5, 6), (6, 7), (7, 8), (9, 11), (10, 12))
FADE_WEIGHTS = (40, 80, 120, 159, 199, 239)


def task_shape(recipe):
    return tuple((task['type_id'], task['dependencies']) for task in recipe['tasks'])


def compile_settled_draw_carry(topology, payload, context, *, outgoing, incoming, phase, age):
    """Use a source-witnessed final draw sample and the matching six-update fade."""
    if (type(age) is not int or not 0 <= age < len(FADE_WEIGHTS) or type(phase) is not int or phase != 65535
        or type(outgoing) is not int or type(incoming) is not int or outgoing == incoming
        or not all(0 <= index < context['resource_count'] for index in (outgoing, incoming))):
        raise ValueError('Bound outgoing and incoming draws with a completed outgoing phase required')

    original = decode(topology, payload, context)
    if task_shape(original) != SOURCE_TASKS or original['payload']['opaque_tail_raw']:
        raise ValueError('Expected the paired incoming draw with zero padding')
    fields = {field['name']: field['raw'] for field in original['payload']['fields']}
    weight = FADE_WEIGHTS[age]
    original_mask = {'count': 1, 'op0.kind': 0, 'op0.named_index': 0}
    if age > 0:
        original_mask.update({'count': 3, 'op1.kind': 0, 'op1.named_index': 0, 'op2.kind': 2,
                              'op2.operand0': 0, 'op2.operand1': 1, 'op2.weight_raw8': 255})
    actual_mask = {key.removeprefix('task8.mask.'): value for key, value in fields.items()
                   if key.startswith('task8.mask.')}
    if (fields['task5.sample.resource_index'] != incoming or fields['task6.sample.resource_index'] != incoming
        or fields['task5.sample.normalized_time_raw16'] != fields['task6.sample.normalized_time_raw16']
        or fields['task7.blend.has_mask'] or fields['task7.blend.weight_raw8'] != weight
        or fields['task8.blend.weight_raw8'] != weight or actual_mask != original_mask):
        raise ValueError('Expected matching incoming samples and the recorded upper-body fade')

    raw = int.from_bytes(payload, 'little')
    parts = {new: [uncoupled_task_payload(raw, original['tasks'][old])] for old, new in RETAINED_TASKS}
    mask_bits = context['mask_index_bits']
    parts[5] = [(outgoing, context['resource_index_bits']), (phase, 16)]
    parts[9] = [(weight, 8), (0, 1)]
    # Interpolate the same named weapon mask that weights the two action poses.
    parts[10] = [(255, 8), (1, 1), (3, 5), (0, 3), (0, mask_bits), (0, 3), (0, mask_bits),
                 (2, 3), (0, 2), (1, 2), (weight, 8)]
    count_bits = len(HANDOFF_TASKS).bit_length()
    topology_parts = [(count_bits, 4), (len(HANDOFF_TASKS), count_bits)]
    for kind, dependencies in HANDOFF_TASKS:
        topology_parts.extend([(kind, 5), *((dep, count_bits) for dep in dependencies)])
    new_topology = pack(topology_parts)
    new_payload = pack([(fields['header'], 32), *(part for i in range(len(HANDOFF_TASKS)) for part in parts[i])])

    rebuilt = decode(new_topology, new_payload, context)
    rebuilt_raw = int.from_bytes(new_payload, 'little')
    if (task_shape(rebuilt) != HANDOFF_TASKS
        or any(uncoupled_task_payload(rebuilt_raw, rebuilt['tasks'][i]) != parts[i][0] for _, i in RETAINED_TASKS)):
        raise ValueError('Handoff must preserve the original locomotion, draw, Aim and Snap tasks')
    return new_topology, new_payload
