"""Initialize client interpolation before a source-timed airborne crouch."""

from collections import defaultdict
import math

from .current_capture_2000938 import destination_dockcase_v1 as io


INITIALIZATION_LEAD = 4


def field_cell(write):
    return write['tick'], write['entity_index'], tuple(write['field_path'])


def add_zero_publications(root_writes, cases, prior_writes=()):
    """Seed both offsets at verified zero-state, same-generation lead-in packets.

    The caller must establish ordinary packet availability and zero resident offsets
    on both lifetimes at ``crouch - 4`` before scheduling these publications.
    """
    writes = list(root_writes)
    occupied = {field_cell(write) for write in writes}
    protected = {field_cell(write) for write in prior_writes}
    io.require(len(occupied) == len(writes) and not occupied & protected,
               'Root schedule contains duplicate or protected packet fields')
    by_generation = defaultdict(list)
    for write in writes:
        key = write['tick'], write['entity_index'], write['class_id'], write['serial']
        by_generation[key].append(write)

    for case in cases:
        tick = case['crouch']
        io.require(type(tick) is int and tick >= INITIALIZATION_LEAD,
                   'Airborne crouch requires an ordinary lead-in label')
        for subject in (case['pawn'], case['held']):
            key = tick, subject['entity'], subject['class_id'], subject['serial']
            onset = by_generation[key]
            io.require(len(onset) == 1, 'One onset write required for each exact held generation')
            value = onset[0]['value']
            io.require(value['type'] == 'quantizedf32' and math.isfinite(value['value']['value'])
                       and value['value']['value'] < 0, 'A negative quantized crouch onset required')
            seed = dict(onset[0], tick=tick - INITIALIZATION_LEAD,
                        value=dict(type='quantizedf32', value=dict(value=0., max_abs_error=0.)))
            cell = field_cell(seed)
            io.require(cell not in occupied and cell not in protected,
                       f'Airborne crouch initialization overlaps an existing publication at {cell}')
            occupied.add(cell)
            writes.append(seed)
    return sorted(writes, key=field_cell)


def interrupted_release_writes(clock, pawn_path, weapon_path, prior_writes=()):
    """Use the recorded stance edge and receiver offset to preserve a midair release."""
    tick, pawn, held = clock['crouch'], clock['body'], clock['held']
    rows = clock['states']
    lead = INITIALIZATION_LEAD
    active = held['entity'] | (held['serial'] << 14)
    offsets = list(range(-lead, len(rows) - lead))
    io.require(len(rows) > lead + 2
               and [(row['label'], row['offset']) for row in rows] == [(tick + dt, dt) for dt in offsets]
               and all(row['active'] == active and row['resident_root'] == 0. for row in rows),
               'Interrupted release requires one held generation and consecutive neutral source labels')

    motion = [row['movement_root'] for row in rows]
    curve = motion[lead:]
    release = next((i for i, z in enumerate(curve) if z > 0.), None)
    restore = next((i for i, z in enumerate(curve) if z == 0.), None)
    io.require(all(math.isfinite(z) for z in motion) and not any(motion[:lead])
               and release is not None and restore is not None and 0 < release < restore < len(curve) - 1
               and all(z < 0. for z in curve[:release]) and all(z > 0. for z in curve[release:restore])
               and all(a < b for a, b in zip(curve[:release], curve[1:release]))
               and all(a > b for a, b in zip(curve[release:restore], curve[release+1:restore+1]))
               and not any(curve[restore:]),
               'Interrupted release requires a negative crouch fade, positive release fade and zero restore')
    io.require(all(row['duck'] == float(0 <= row['offset'] < release) for row in rows)
               and all(not row['flags'] & 1 for row in rows[lead:lead+release+1]),
               'The signed offset change must align with airborne stance edges')

    def write(subject, path, age, value):
        return dict(tick=tick+age, entity_index=subject['entity'], class_id=subject['class_id'],
                    serial=subject['serial'], field_path=path,
                    value=dict(type='quantizedf32', value=dict(value=value, max_abs_error=.025 if value else 0.)))

    writes = [write(pawn, pawn_path, age, value) for age, value in enumerate(curve[:restore+1])]
    release_delta = curve[release] - curve[release-1]
    writes += [write(held, weapon_path, age, value)
               for age, value in ((0, curve[0]), (1, 0.), (release, release_delta), (release+1, 0.))]
    return add_zero_publications(writes, [dict(crouch=tick, pawn=pawn, held=held)], prior_writes)
