"""Read generation, parent and render flags for every HUD scene in the actor tree."""

import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, resolve
from .readonly_hud_pose_2000948_v1 import BOUND_KEYS, LINKS, hud_pose_links, link_offsets
from .readonly_hud_render_component_2000948_v1 import read_component, render_layout
from .readonly_scene_owner_2000948_v1 import CHUNKS, scene_owner


HUD_ROLES = {link[3]: role for role, link in LINKS.items()}
SIMULATION_CLOCK_KEYS = ('pointer', 'tick_candidate', 'time_candidate')


def hud_candidates(scenes, inventory, arms_handle):
    owned = [row for row in inventory['rows'] if row['pawn_index'] == scenes['index']]
    children = [child for row in owned for child in row.get('hud_scene_children', ())]
    collected = [*scenes['pawn_children'], *scenes['weapon_children'], *owned, *children]
    by_scene = {row['scene']: row for row in collected}
    candidates = []
    for scene, row in by_scene.items():
        identity = row.get('owner_identity', {})
        role = HUD_ROLES.get(identity.get('rtti', {}).get('type_name'))
        if role is None:
            continue
        parent = by_scene.get(row['parent_scene'], {})
        parent_identity = parent.get('owner_identity', {})
        parent_type = parent_identity.get('rtti', {}).get('type_name')
        parent_handle = parent_identity.get('full_handle')
        if row['parent_scene'] == scenes['pawn']['scene']:
            parent_role, parent_handle = 'pawn', scenes['pawn_full_handle']
        elif row['parent_scene'] == scenes['weapon']['scene']:
            parent_role, parent_handle = 'held_weapon', scenes['active_weapon_full_handle']
        elif parent_type == LINKS['hud_arms'][3]:
            parent_role = 'linked_arms' if parent_handle == arms_handle else 'other_arms'
        elif parent.get('owner_full_handle') == scenes['pawn_full_handle']:
            parent_role = 'other_owned_entity'
        else:
            parent_role = 'other'
        candidates.append(dict(scene=scene, entity=row['owner_entity'], role=role,
                               full_handle=identity['full_handle'], model_name=row['model_name'],
                               parent_scene=row['parent_scene'], parent_role=parent_role,
                               parent_full_handle=parent_handle, parent_dormant=parent.get('dormant'),
                               dormant=row['dormant']))
    return sorted(candidates, key=lambda row: row['full_handle'])


def linked_generation(reader, handle):
    if handle in (0, 0xfffffffe, 0xffffffff):
        return dict(status='unset')
    index = handle & 0x7fff
    table = pointer(reader, reader.client+CHUNKS)
    chunk = number(reader, table+8*(index//512), 'Q')
    if not chunk:
        return dict(status='empty_chunk')
    record = chunk+112*(index%512)
    entity = number(reader, record, 'Q')
    if not entity:
        return dict(status='empty_slot')
    actual = number(reader, record+16, 'I')
    if actual != handle:
        return dict(status='other_generation', resident_full_handle=actual)
    io.require(resolve(reader, table, handle) == (entity, record), 'Linked HUD generation changed')
    identity = scene_owner(reader, entity)
    return dict(status='resident', full_handle=identity['full_handle'],
                type_name=identity['rtti']['type_name'])


def hud_scene_census(reader, actor, inventory):
    view = hud_pose_links(reader, actor, inventory)
    ref, profile, offsets = render_layout(reader)
    _, link_fields = link_offsets(reader)
    arms_handle = view['links']['hud_arms']['full_handle']

    def take():
        scenes = reader.actor_scenes(actor['index'], actor['source_wire_handle'])
        io.require(all(scenes[key] == actor[key] for key in BOUND_KEYS), 'HUD census actor lifetime changed')
        io.require(all(number(reader, actor[entity]+link_fields[role], 'I') == view['links'][role]['full_handle']
                       for role, (entity, *_) in LINKS.items()), 'HUD links changed during the scene census')
        candidates = hud_candidates(scenes, inventory, arms_handle)
        for row in candidates:
            identity = scene_owner(reader, row['entity'])
            scene = row['scene']
            io.require(identity['full_handle'] == row['full_handle']
                       and pointer(reader, row['entity']+0x330) == scene
                       and number(reader, scene+0x38, 'Q') == row['parent_scene']
                       and bool(number(reader, scene+0x103, 'B')) == row['dormant'],
                       'HUD census scene generation, parent or dormancy changed')
            row['render_component'] = read_component(reader, row['entity'], profile, offsets)
        return dict(candidates=candidates, explicit_arms_generation=linked_generation(reader, arms_handle))

    for _ in range(40):
        before = reader.clock()
        first, second = take(), take()
        after = reader.clock()
        if first == second and all(before[key] == after[key] == view['native_clock'][key]
                                  for key in SIMULATION_CLOCK_KEYS):
            view['scene_census'] = dict(**first, before_clock=before, after_clock=after, profile=ref,
                                        two_pass_equal=True)
            return view
        time.sleep(.003)
    raise ValueError('HUD scene census did not settle within one native clock sample')
