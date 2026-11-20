"""Read paired HUD render-component flags without evaluating or saving frames."""

from pathlib import Path
import time

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number, pointer, string
from .readonly_hud_pose_2000948_v1 import BOUND_KEYS, hud_pose_links
from .readonly_scene_owner_2000948_v1 import CLIENT_SHA, object_rtti, scene_owner


PROFILE = Path(__file__).parents[1]/'profiles/hud_render_component_2000948.json'
FLAGS = ('m_bIsRenderingWithViewModels', 'm_bEnableRendering', 'm_bInterpolationReadyToDraw')


def render_layout(reader):
    if hasattr(reader, '_hud_render_component_layout'):
        return reader._hud_render_component_layout
    ref, profile = io.document(PROFILE)
    io.require(profile['schema'] == 'native-hud-render-component.2000948.v1'
               and profile['client']['sha256'] == CLIENT_SHA == reader.modules['client.dll']['sha256']
               and profile['type_name'] == '.?AVCRenderComponent@@', 'Exact HUD render-component profile required')
    expected = {'C_BaseEntity': {'m_pRenderComponent'}, 'CRenderComponent': set(FLAGS)}
    io.require(set(profile['classes']) == set(expected), 'Complete render-component schema required')
    offsets = {}
    for name, cls in profile['classes'].items():
        record = reader.client + int(cls['class_record_rva'], 16)
        io.require(string(reader, pointer(reader, record+8, 1)) == name
                   and number(reader, record+32, 'I') == cls['size']
                   and number(reader, record+36, 'H') == cls['field_count'], 'Loaded render class differs')
        array = pointer(reader, record+48)
        named = set()
        for field in cls['fields']:
            slot = reader.client + int(field['field_record_rva'], 16)
            key = field['name']
            io.require(array <= slot < array+32*cls['field_count'] and (slot-array) % 32 == 0
                       and key == string(reader, pointer(reader, slot, 1)) and key not in named
                       and number(reader, slot+16, 'I') == field['offset'] < cls['size'],
                       'Loaded render field differs')
            named.add(key)
            offsets[key] = field['offset']
        io.require(named == expected[name], 'Incomplete render field set')
    reader._hud_render_component_layout = ref, profile, offsets
    return reader._hud_render_component_layout


def read_component(reader, entity, profile, offsets):
    slot = entity+offsets['m_pRenderComponent']
    component = number(reader, slot, 'Q')
    if not component:
        return dict(component_present=False)
    vtable = reader.client+profile['primary_vtable_rva']
    io.require(pointer(reader, component) == vtable
               and object_rtti(reader, component)['type_name'] == profile['type_name'],
               'Render-component RTTI differs')
    flags = {key: number(reader, component+offsets[key], 'B') for key in FLAGS}
    io.require(all(value in (0, 1) for value in flags.values()) and number(reader, slot, 'Q') == component,
               'Invalid or unstable render component')
    return dict(component_present=True, flags=flags)


def hud_render_pose_links(reader, actor, inventory):
    ref, profile, offsets = render_layout(reader)
    view = hud_pose_links(reader, actor, inventory)
    owners = {'pawn': actor['pawn_entity'], 'held_weapon': actor['weapon_entity']}
    owners.update({role: model['pose']['entity'] for role, model in view['models'].items()})
    handles = {role: scene_owner(reader, entity)['full_handle'] for role, entity in owners.items()}
    for role, model in view['models'].items():
        io.require(handles[role] == model['full_handle'], 'HUD model lifetime changed before render observation')
    def take():
        bound = reader.bound_actor(actor['index'], actor['source_wire_handle'])
        io.require(all(bound[key] == actor[key] for key in BOUND_KEYS), 'Render observation actor changed')
        for role, entity in owners.items():
            io.require(scene_owner(reader, entity)['full_handle'] == handles[role], 'Render owner generation changed')
        return {role: read_component(reader, entity, profile, offsets) for role, entity in owners.items()}

    for _ in range(40):
        before = reader.clock()
        first, second = take(), take()
        after = reader.clock()
        if first == second and before == after:
            io.require(all(before[key] == view['native_clock'][key] for key in
                           ('pointer', 'tick_candidate', 'time_candidate')), 'Render flags belong to another HUD tick')
            view['render_components'] = dict(profile=ref, native_clock=before, two_pass_equal=True, roles=first)
            return view
        time.sleep(.003)
    raise ValueError('Render-component flags did not settle within one native clock sample')
