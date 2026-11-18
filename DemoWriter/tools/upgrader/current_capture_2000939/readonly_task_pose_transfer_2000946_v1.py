"""Bracket actual task output, mapped scene input and working local poses.

Byte equality establishes a buffer relationship, not a render or source epoch.
All buffers are observed; no native getter, allocator or engine call is used.
"""
import hashlib
import math
from pathlib import Path
import struct

from .readonly_runtime_aim_tasks_2000946_v4 import RuntimeTaskReader as StatusReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number, pointer

PROFILE = Path(__file__).parents[1]/'profiles/task_pose_transfer_2000946_v1.json'
PROFILE_SHA = '910A7E7B7D091F418C1DBE334589ABB6A3ED2F8073232773C920B38FFFE5E67B'


def digest(raw):
    return hashlib.sha256(raw).hexdigest().upper()


def compare_mapped(task, scene_input, working, mapping, names):
    io.require(len(scene_input) == len(working) == len(mapping)*32 == len(names)*32 and
               len(task) % 32 == 0 and all(-1 <= k < len(task)//32 for k in mapping),
               'Complete bounded bone mapping required')
    mapped = [i for i, k in enumerate(mapping) if k >= 0]
    input_diff = [i for i in mapped if scene_input[i*32:(i+1)*32] != task[mapping[i]*32:(mapping[i]+1)*32]]
    working_diff = [i for i in range(len(mapping)) if working[i*32:(i+1)*32] != scene_input[i*32:(i+1)*32]]
    selected = []
    for i in mapped:
        if names[i] not in ('head_0', 'eye_target', 'hand_R', 'hand_L', 'foot_R', 'foot_L', 'weapon_hand_R', 'wpn'):
            continue
        k = mapping[i]
        selected.append(dict(model_index=i, task_index=k, name=names[i], task_hex=task[k*32:(k+1)*32].hex(),
                             input_hex=scene_input[i*32:(i+1)*32].hex(), working_hex=working[i*32:(i+1)*32].hex()))
    return dict(mapped_bones=len(mapped), unmapped_indices=[i for i, k in enumerate(mapping) if k < 0],
                task_sha256=digest(task), scene_input_sha256=digest(scene_input), working_sha256=digest(working),
                input_task_difference_indices=input_diff, working_input_difference_indices=working_diff,
                selected_bones=selected, transform_component_interpretation_qualified=False)


class TransferReader(StatusReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.transfer_ref, self.transfer_profile = io.document(PROFILE)
            io.require(self.transfer_ref['sha256'] == PROFILE_SHA, 'Exact pose transfer profile required')
            self.transfer_module_declarations = {}
            for module in self.transfer_profile['modules']:
                self.transfer_module_declarations[module['name']] = module
                loaded = self.runtime_task_modules.get(module['name'])
                if loaded is None:
                    continue
                io.require(loaded['module'] == module['module'], 'Pose transfer module differs')
                for span in module['witnesses']:
                    code = bytes.fromhex(span['bytes'])
                    io.require(read(self, loaded['base']+int(span['rva'], 16), len(code)) == code,
                               'Loaded pose transfer code differs: '+span['name'])
            ref, profile = io.document(Path(self.transfer_profile['pose_cache_profile']['path']))
            io.require(ref == self.transfer_profile['pose_cache_profile'] and ref['sha256'] ==
                       'EF68E9DA093E87BE206F6B035E385471E69F3236E6B57D9707A59B0D6FD85F74',
                       'Exact existing task pose layout proof required')
            for span in profile['witnesses']:
                code = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(code)) == code,
                           'Loaded task pose layout witness differs')
        except BaseException:
            self.close()
            raise

    def _aim_factory(self, state):
        p = self.transfer_profile
        context = state['controller']+p['task_context_in_controller']
        count, flags = struct.unpack('<iI', read(self, context+p['factory_count'], 8))
        capacity = flags & 0x7fffffff
        io.require(p['aim_type_id'] < count <= capacity <= 128, 'Bounded actual Aim factory index required')
        entries = context+p['factory_data']
        if capacity > p['inline_capacity']:
            entries = pointer(self, entries)
        slot = entries+p['aim_type_id']*p['factory_stride']
        entry = read(self, slot, 16)
        descriptor = struct.unpack_from('<Q', entry, 8)[0]
        creator = pointer(self, descriptor+p['creator_in_descriptor'])
        matches = [(name, m) for name, m in self.runtime_task_modules.items()
                   if creator == m['base']+self.transfer_module_declarations[name]['aim_creator']]
        io.require(len(matches) == 1, 'Actual Aim factory must bind to its verified concrete constructor')
        name, module = matches[0]
        io.require(all(t['vtable'] == module['base']+module['aim_vtable']
                       for t in state['tasks'] if 'aim' in t), 'Actual factory and live Aim class differ')
        io.require(read(self, slot, 16) == entry and
                   pointer(self, descriptor+p['creator_in_descriptor']) == creator and
                   read(self, context+p['factory_count'], 8) == struct.pack('<iI', count, flags),
                   'Actual Aim factory changed across paired reads')
        return dict(context=context, count=count, capacity=capacity, type_id=p['aim_type_id'],
                    entry_hex=entry.hex(), descriptor=descriptor, creator=creator, creator_module=name,
                    creator_rva=hex(creator-module['base']), loaded_constructor_and_reset_witnesses=True,
                    physical_cache_epoch_qualified=False)

    def _pose_buffers(self, actor, state):
        p = self.transfer_profile
        final = pointer(self, state['system']+p['final_output_group'])
        header = read(self, final, 16)
        count, flags = struct.unpack_from('<iI', header)
        capacity = flags & 0x7fffffff
        io.require(1 <= count <= capacity <= 64, 'Bounded actual output pose group required')
        poses = final+8 if capacity <= p['inline_capacity'] else pointer(self, final+8)
        pose = poses
        skeleton = pointer(self, pose)
        context = state['controller']+p['task_context_in_controller']
        io.require(pointer(self, pointer(self, context)) == skeleton,
                   'Final primary pose must use the actual serialization-context skeleton')
        bones = number(self, skeleton+8, 'i')
        io.require(1 <= bones <= 256 and number(self, pose+0x38, 'I') != 0,
                   'Initialized bounded primary task output required')
        task_header = read(self, pose+8, 24)
        task_count, pad, task_data, task_capacity, task_flags = struct.unpack('<iIQII', task_header)
        io.require(task_count == bones <= task_capacity <= 4096, 'Bone-matched primary task transforms required')
        task = read(self, task_data, bones*32)
        scene = actor['pawn']['scene']
        model = actor['pawn']['model_object']
        physical_bones = actor['pawn']['bone_count']
        maps_count = number(self, model+p['model_maps_count'], 'i')
        io.require(1 <= maps_count <= 128, 'Bounded model skeleton mappings required')
        maps_data = pointer(self, model+p['model_maps_data'])
        maps_raw = read(self, maps_data, maps_count*p['model_map_stride'])
        matches = []
        for i in range(maps_count):
            binding = struct.unpack_from('<Q', maps_raw, i*p['model_map_stride'])[0]
            if binding and number(self, binding, 'Q') == skeleton:
                matches.append(maps_data+i*p['model_map_stride']+8)
        io.require(len(matches) == 1, 'One actual model mapping for primary task skeleton required')
        mapping_object, = matches
        io.require(number(self, mapping_object, 'i') == physical_bones, 'All physical model bones must have mapping entries')
        mapping_data = pointer(self, mapping_object+8)
        mapping_raw = read(self, mapping_data, physical_bones*4)
        mapping = list(struct.unpack('<'+'i'*physical_bones, mapping_raw))
        local = []
        for offset in (p['scene_input_descriptor'], p['scene_working_descriptor']):
            raw = read(self, scene+offset, 24)
            resource, data = struct.unpack_from('<QQ', raw)
            io.require(number(self, resource, 'Q') == model, 'Scene local pose model differs')
            local.append((raw, data, read(self, data, physical_bones*32)))
        io.require(all(math.isfinite(x) for raw in (task, local[0][2], local[1][2])
                       for x in struct.unpack('<'+'f'*(len(raw)//4), raw)), 'Finite complete local transform buffers required')
        comparison = compare_mapped(task, local[0][2], local[1][2], mapping, actor['pawn']['names'])
        io.require(read(self, final, 16) == header and read(self, pose+8, 24) == task_header and
                   read(self, maps_data, len(maps_raw)) == maps_raw and
                   read(self, mapping_data, len(mapping_raw)) == mapping_raw and
                   read(self, task_data, len(task)) == task and
                   all(read(self, scene+offset, 24) == raw and read(self, data, len(values)) == values
                       for offset, (raw, data, values) in zip((0x150, 0x180), local)),
                   'Task and scene pose buffers changed across paired reads')
        return dict(final_output_group=final, group_header_hex=header.hex(), primary_pose=pose,
                    primary_skeleton=skeleton, primary_bone_count=bones, task_local_header_hex=task_header.hex(),
                    model_mapping=mapping_object, mapping=mapping, scene_input_header_hex=local[0][0].hex(),
                    working_header_hex=local[1][0].hex(), **comparison)

    def _runtime_state(self, actor):
        state = super()._runtime_state(actor)
        state['transfer_profile'] = self.transfer_ref
        state['actual_aim_factory'] = self._aim_factory(state)
        state['pose_buffers'] = self._pose_buffers(actor, state)
        return state
