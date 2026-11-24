"""Read the visible-viewmodel candidates bound to an owned in-eye actor."""

from math import dist

from .current_capture_2000938.destination_dockcase_v1 import require
from .current_capture_2000939.readonly_scene_owner_2000948_v1 import object_rtti
from .readonly_pose_metrics_v1 import angle
from .readonly_scene_metadata_v1 import number, pointer, resolve


ARM_TYPE = '.?AVC_CS2HudModelArms@@'
WEAPON_TYPE = '.?AVC_CS2HudModelWeapon@@'
FLAGS = ('m_bIsRenderingWithViewModels', 'm_bEnableRendering', 'm_bInterpolationReadyToDraw')
INVALID = frozenset((0, 0xfffffffe, 0xffffffff))


class HudAttachmentReader:
    def __init__(self, reader, *, client_sha, entity_table_rva):
        require(reader.modules['client.dll']['sha256'] == client_sha, 'Exact loaded HUD client required')
        self.reader = reader
        self.client_sha = client_sha
        self.table_rva = entity_table_rva
        field = reader.field
        self.arm_handle = field('C_CSPlayerPawn', 'm_hHudModelArms')
        self.weapon_handle = field('C_EconEntity', 'm_hViewmodelAttachment')
        self.scene = field('C_BaseEntity', 'm_pGameSceneNode')
        self.render = field('C_BaseEntity', 'm_pRenderComponent')
        self.viewmodel = field('C_BaseEntity', 'm_bRenderWithViewModels')
        self.owner = field('CGameSceneNode', 'm_pOwner')
        self.parent = field('CGameSceneNode', 'm_pParent')
        self.first = field('CGameSceneNode', 'm_pChild')
        self.next = field('CGameSceneNode', 'm_pNextSibling')
        self.flags = {name: field('CRenderComponent', name) for name in FLAGS}

    def type_name(self, entity):
        return object_rtti(self.reader, entity, module_sha=self.client_sha)['type_name']

    def children(self, root):
        reader = self.reader
        queue = [root]
        seen = {root}
        for parent in queue:
            child = number(reader, parent + self.first, 'Q')
            while child:
                require(len(seen) < 65 and child not in seen and number(reader, child + self.parent, 'Q') == parent,
                        'Bounded, reciprocal HUD scene tree required')
                seen.add(child)
                queue.append(child)
                yield child
                child = number(reader, child + self.next, 'Q')

    def loaded_model(self, entity, table):
        reader = self.reader
        scene = pointer(reader, entity + self.scene)
        handle = number(reader, pointer(reader, entity + 16) + 16, 'I')
        require(resolve(reader, table, handle)[0] == entity, 'HUD object lifetime changed')
        pose = reader.object_pose(entity)
        require(pose['scene'] == scene, 'HUD scene owner changed')
        component = number(reader, entity + self.render, 'Q')
        flags = {}
        if component:
            require(self.type_name(component) == '.?AVCRenderComponent@@', 'Expected native render component')
            flags = {name: number(reader, component + offset, 'B') for name, offset in self.flags.items()}
            require(set(flags.values()) <= {0, 1}, 'Expected Boolean render flags')
        viewmodel = number(reader, entity + self.viewmodel, 'B')
        require(viewmodel in (0, 1), 'Expected Boolean viewmodel flag')
        return pose, dict(handle=handle, model=pose['model_name'], parent_scene=pose['parent_scene'],
                          dormant=pose['dormant'], render_flags=flags, viewmodel=bool(viewmodel),
                          ready=bool(flags) and all(flags.values()) and not pose['dormant'] and bool(viewmodel))

    def take(self, pawn, wire):
        reader = self.reader
        actor = reader.bound_actor(pawn, wire)
        table = pointer(reader, reader.client + self.table_rva)
        full = number(reader, actor['pawn_entity'] + self.arm_handle, 'I')
        explicit_weapon = number(reader, actor['weapon_entity'] + self.weapon_handle, 'I')
        weapon_scene = pointer(reader, actor['weapon_entity'] + self.scene)
        world = reader.object_pose(actor['weapon_entity'])
        result = dict(pawn=pawn, pawn_wire=wire, active_weapon=actor['active_weapon_wire_handle'],
                      active_weapon_full=actor['active_weapon_full_handle'], world_weapon=world['model_name'],
                      explicit_arms=full, explicit_weapon=explicit_weapon, arms=None, weapons=[],
                      inspected_child_scenes=0, selected_weapon=None, attachment=None)
        if full in INVALID:
            return result

        arm_entity, _ = resolve(reader, table, full)
        require(self.type_name(arm_entity) == ARM_TYPE, 'Explicit HUD arms type differs')
        arms, arm_summary = self.loaded_model(arm_entity, table)
        require(arm_summary['handle'] == full, 'Explicit HUD arms generation changed')
        result['arms'] = arm_summary
        roots = {arms['scene']: 'hud_arms', weapon_scene: 'held_weapon'}
        scenes = dict.fromkeys(child for root in roots for child in self.children(root))
        matches = []
        result['inspected_child_scenes'] = len(scenes)
        for child in scenes:
            entity = number(reader, child + self.owner, 'Q')
            if not entity or self.type_name(entity) != WEAPON_TYPE:
                continue
            pose, summary = self.loaded_model(entity, table)
            require(pose['scene'] == child, 'HUD weapon primary scene differs')
            summary['parent_role'] = roots.get(summary['parent_scene'], 'other')
            result['weapons'].append(summary)
            if summary['model'] == result['world_weapon']:
                matches.append((pose, summary))

        direct = [pair for pair in matches if pair[1]['handle'] == explicit_weapon]
        require(len(direct) <= 1, 'Multiple HUD weapon scenes claim the same handle')
        selected = (direct or matches)
        if len(selected) == 1:
            pose, summary = selected[0]
            result['selected_weapon'] = summary
            if 'wpn' in arms['names']:
                anchor = arms['records'][arms['names'].index('wpn')]
                root = pose['records'][0]
                result['attachment'] = dict(distance=dist(anchor[:3], root[:3]),
                                            degrees=angle(anchor[4:8], root[4:8]))
        require(reader.bound_actor(pawn, wire) == actor and pointer(reader, reader.client + self.table_rva) == table,
                'Active actor changed during HUD scene inspection')
        return result
