"""Observe schema-bound HUD links and paired cached poses on client 2000948."""

import math
from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_pose_metrics_v1 import angle
from ..readonly_scene_metadata_v1 import number, pointer, string
from .readonly_scene_owner_2000948_v1 import CLIENT_SHA, scene_owner


PROFILE = Path(__file__).parents[1]/'profiles/hud_links_2000948.json'
LINKS = {
    'hud_arms': ('pawn_entity', 'C_CSPlayerPawn', 'm_hHudModelArms', '.?AVC_CS2HudModelArms@@'),
    'hud_weapon': ('weapon_entity', 'C_EconEntity', 'm_hViewmodelAttachment', '.?AVC_CS2HudModelWeapon@@'),
}
BOUND_KEYS = ('pawn_full_handle', 'active_weapon_full_handle', 'pawn_entity', 'weapon_entity')


def link_offsets(reader):
    if hasattr(reader, '_hud_link_offsets'):
        return reader._hud_link_offsets
    ref, profile = io.document(PROFILE)
    io.require(profile['schema'] == 'native-hud-model-handle-fields.2000948.v1'
               and profile['client_sha256'] == CLIENT_SHA == reader.modules['client.dll']['sha256']
               and set(profile['classes']) == {link[1] for link in LINKS.values()},
               'Exact current HUD model handle profile required')
    offsets = {}
    for role, (_, name, field_name, _) in LINKS.items():
        cls = profile['classes'][name]
        record = reader.client + int(cls['class_record_rva'], 16)
        io.require(string(reader, pointer(reader, record+8, 1)) == name
                   and number(reader, record+32, 'I') == cls['size']
                   and number(reader, record+36, 'H') == cls['field_count'],
                   'Loaded HUD handle class differs: '+name)
        field, = cls['fields']
        array = pointer(reader, record+48)
        slot = reader.client + int(field['field_record_rva'], 16)
        io.require(array <= slot < array+32*cls['field_count'] and (slot-array) % 32 == 0
                   and field['name'] == string(reader, pointer(reader, slot, 1)) == field_name
                   and number(reader, slot+16, 'I') == field['offset'] <= cls['size']-4,
                   'Loaded HUD handle field differs: '+field_name)
        offsets[role] = field['offset']
    reader._hud_link_offsets = ref, offsets
    return ref, offsets


def select_hud_model(rows, role, full, model):
    candidates = [row for row in rows if row.get('owner_identity', {}).get('rtti', {}).get('type_name')
                  == LINKS[role][3]]
    matching = [row for row in candidates if model is None or row['model_name'] == model]
    direct = [row for row in candidates if row['owner_identity']['full_handle'] == full]
    absent = full in (0, 0xfffffffe, 0xffffffff)
    io.require(len(direct) <= 1, 'Multiple scenes claim one explicit HUD handle')
    if direct:
        status = 'matching_model' if direct[0] in matching else 'different_model'
    else:
        status = 'unset' if absent else 'outside_selected_scene_tree'
    selected = direct[0] if status == 'matching_model' else matching[0] if len(matching) == 1 else None
    return selected, dict(field=LINKS[role][2], full_handle=full, status=status,
                          typed_scene_count=len(candidates), matching_scene_count=len(matching),
                          selection=('explicit' if status == 'matching_model' else 'unique_typed_scene')
                          if selected else None)


def hud_pose_links(reader, actor, inventory):
    ref, offsets = link_offsets(reader)
    scenes = reader.actor_scenes(actor['index'], actor['source_wire_handle'])
    io.require(all(scenes[key] == actor[key] for key in BOUND_KEYS), 'HUD actor lifetime differs from pose')
    arms_in_inventory = [row for row in inventory['rows'] if row['pawn_index'] == actor['index']
                         and row.get('owner_identity', {}).get('rtti', {}).get('type_name') == LINKS['hud_arms'][3]]
    scene_rows = scenes['pawn_children'] + scenes['weapon_children']
    scene_rows += [child for arm in arms_in_inventory for child in arm.get('hud_scene_children', ())]
    rows = {row['scene']: row for row in scene_rows + arms_in_inventory}
    parents = {scenes['pawn']['scene']: 'pawn', scenes['weapon']['scene']: 'held_weapon'}
    parents.update({row['scene']: 'hud_arms' for row in arms_in_inventory})
    viewmodels_offset = reader.field('C_BaseEntity', 'm_bRenderWithViewModels')
    cached = {}

    def read_pose(row):
        entity, scene = row['owner_entity'], row['scene']
        if scene not in cached:
            pose = reader.object_pose(entity)
            io.require(pose['scene'] == scene and pose['model_name'] == row['model_name']
                       and pose['model_object'] == row['model_object'], 'HUD scene model differs')
            cached[scene] = pose
        pose = reader.reread_object_pose(cached[scene])
        pose.update(parent_scene=number(reader, scene+0x38, 'Q'),
                    parent_attachment=number(reader, scene+0x100, 'h'),
                    dormant=bool(number(reader, scene+0x103, 'B')))
        return pose

    def take():
        bound = reader.bound_actor(actor['index'], actor['source_wire_handle'])
        io.require(all(bound[key] == actor[key] for key in BOUND_KEYS), 'HUD actor lifetime changed')
        links, models = {}, {}
        for role, (key, *_) in LINKS.items():
            full = number(reader, bound[key]+offsets[role], 'I')
            model = scenes['weapon']['model_name'] if role == 'hud_weapon' else None
            row, links[role] = select_hud_model(rows.values(), role, full, model)
            if row is None:
                continue
            entity = row['owner_entity']
            pose = read_pose(row)
            identity = row['owner_identity']
            io.require(scene_owner(reader, entity) == identity
                       and pose['parent_scene'] == row['parent_scene'] and pose['dormant'] == row['dormant'],
                       'HUD scene generation, model or parent changed: '+role)
            models[role] = dict(pose=pose, parent_role=parents.get(pose['parent_scene'], 'other'),
                                render_with_viewmodels=bool(number(reader, entity+viewmodels_offset, 'B')),
                                full_handle=identity['full_handle'])
        return dict(links=links, models=models)

    for _ in range(40):
        before = reader.clock()
        first, second = take(), take()
        after = reader.clock()
        if first == second and before == after:
            break
        time.sleep(.003)
    else:
        raise ValueError('HUD links and cached poses did not settle within one native clock sample')

    arms, weapon = (first['models'].get(role, {}).get('pose') for role in LINKS)
    gap = None
    if arms and weapon and 'wpn' in arms['names']:
        anchor = arms['records'][arms['names'].index('wpn')]
        root = weapon['records'][0]
        gap = dict(distance=math.dist(anchor[:3], root[:3]), angle_degrees=angle(anchor[4:8], root[4:8]))
    return dict(profile=ref, two_pass_equal=True, native_clock=before, **first, hud_weapon_to_arm_wpn=gap,
                renderer_submission_qualified=False, coordinate_space_qualified=False)
