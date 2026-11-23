"""Build an airborne crouch branch from the source actor's direction and clock."""

from fractions import Fraction
import re

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .compile_crouched_jump_body_v1 import compile_body_stance


DIRECTION_CLIP = re.compile(
    r'(jump|inair)_(n|ne|e|se|s|sw|w|nw|stand)_knife\.vnmclip_c'
)
JUMP_STARTS = {'jump_additive_start.vnmclip_c', 'jump_additive_crouch_start.vnmclip_c'}


def stance_fraction(tick, crouch, release):
    """The task's duck blend uses a 5/64 step at the observed 64 Hz rate."""
    if crouch >= release:
        raise ValueError('Expected one crouch followed by a release')
    if tick < crouch:
        return Fraction(0)
    held = min(Fraction(1), Fraction(5 * (min(tick, release - 1) - crouch + 1), 64))
    # If the crouch was released during the rise, fade from the last held weight.
    if tick >= release:
        return max(Fraction(0), held - Fraction(5 * (tick - release + 1), 64))
    return held


def inair_phases(first, last, crouch, release, *, standing_duration, crouched_duration):
    """Accumulate one normalized clock using the previous tick's stance blend."""
    if last < first or not 0 < standing_duration <= crouched_duration:
        raise ValueError('Expected a bounded airborne interval and positive clip durations')
    phase = Fraction(0)
    phases = {}
    for tick in range(first, last + 1):
        stance = stance_fraction(tick - 1, crouch, release)
        duration = standing_duration * (1 - stance) + crouched_duration * stance
        phase += Fraction(65535, 64) / duration
        phases[tick] = round(phase) % 65536
    return phases


def compile_airborne_stance(topology, payload, context, mapping, *, weight, additive_phase,
                             inair_phase=None):
    """Apply stance and clock to a single unmasked knife jump/in-air tree."""
    if not 0 <= weight <= 255 or not 0 < additive_phase <= 65535:
        raise ValueError('Invalid source stance or jump-start clock')
    if inair_phase is not None and not 0 <= inair_phase <= 65535:
        raise ValueError('Invalid source in-air phase')

    graph = decode(topology, payload, context)
    fields = {field['name']: field for field in graph['payload']['fields']}
    tasks = graph['tasks']
    resource_count = context['resource_count']
    resource_map_version = next(v for v in mapping.contexts
                                if mapping.context(v)['resource_count'] == resource_count)
    directional = {}
    samples = {}
    additives = []
    for task in tasks:
        i, kind, parents = task['index'], task['type_id'], task['dependencies']
        prefix = f'task{i}.'
        if kind == 1:
            index = fields[prefix + 'sample.resource_index']['raw']
            name = mapping.resource_name(index, resource_map_version)
            directory, basename = name.rsplit('/', 1)
            match = DIRECTION_CLIP.fullmatch(basename)
            clock = fields[prefix + 'sample.normalized_time_raw16']
            if match:
                bank, direction = match.groups()
                directional[i] = (bank, (i,))
                samples[i] = (index, f'{directory}/{bank}_crouch_{direction}_knife.vnmclip_c', clock)
            elif basename in JUMP_STARTS:
                additives.append(clock)
        elif kind == 7 and not fields[prefix + 'blend.has_mask']['raw']:
            if all(p in directional for p in parents):
                left, right = (directional[p] for p in parents)
                if left[0] == right[0]:
                    directional[i] = (left[0], left[1] + right[1])

    body_blends = []
    for task in tasks:
        prefix = f"task{task['index']}."
        if task['type_id'] == 8 and fields[prefix + 'blend.has_mask']['raw']:
            body_blends.append(task)
    def roots(index):
        if index in directional:
            return [index]
        node = tasks[index]
        if node['type_id'] == 7 and not fields[f'task{index}.blend.has_mask']['raw']:
            return [root for parent in node['dependencies'] for root in roots(parent)]
        return []

    body_roots = [root for body in body_blends for root in roots(body['dependencies'][0])]
    if len(body_roots) != 1 or not additives:
        raise ValueError('Expected one primary direction tree and a bounded jump additive')
    root, = body_roots
    bank, leaves = directional[root]
    if (bank == 'inair') != (inair_phase is not None) or len(leaves) != len(set(leaves)):
        raise ValueError('Source clock must match the selected direction bank')
    if len({samples[index][2]['raw'] for index in leaves}) != 1:
        raise ValueError('Direction tree must share one sampler phase')
    for field in additives:
        field['raw'] = additive_phase
    if inair_phase is not None:
        for index in leaves:
            samples[index][2]['raw'] = inair_phase
    payload = encode_fields(graph['payload'])

    crouched_names = []
    if weight:
        crouch_resources = {}
        for i in leaves:
            resource, name, _ = samples[i]
            crouch_resources[resource] = mapping.clip_index(name, resource_map_version)
            crouched_names.append(name)
        topology, payload = compile_body_stance(topology, payload, context, standing_root=root,
            crouch_resources=crouch_resources, crouch_weight=weight)
    return topology, payload, dict(bank=bank, weight=weight, additive_phase=additive_phase,
                                  inair_phase=inair_phase, crouch_clips=crouched_names)
