"""Observe all output poses in native publication order, including overwrites.

The result compares resident buffers only; it does not infer interpolation or
source timing. All values come from paired read-only process observations.
"""
import math
from pathlib import Path
import struct

from .readonly_task_pose_transfer_2000946_v1 import TransferReader as PrimaryReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number, pointer


PROFILE = Path(__file__).parents[1]/'profiles/task_pose_transfer_2000946_v2.json'
PROFILE_SHA = '0CD7D57EEFBC842204719661ECA0059429FD34906222CBEB8F19C2CC7BB8FFAA'


def compare_ordered_groups(groups, scene_input):
    io.require(len(scene_input) % 32 == 0, 'Whole scene transforms required')
    expected = {}
    owners = {}
    overwrites = []
    for index, group in enumerate(groups):
        if not group['initialized'] or group['mapping'] is None:
            continue
        task = bytes.fromhex(group['task_local_hex'])
        mapping = group['mapping']
        io.require(len(mapping)*32 == len(scene_input) and len(task) % 32 == 0 and
                   all(-1 <= k < len(task)//32 for k in mapping), 'Complete valid output-to-model mapping required')
        for model, k in enumerate(mapping):
            if k < 0:
                continue
            if model in expected:
                overwrites.append(dict(bone=model, previous_group=owners[model], next_group=index))
            expected[model] = task[k*32:(k+1)*32]
            owners[model] = index
    return dict(mapped_bones=len(expected), overwrites=overwrites,
                final_owners={str(k): v for k, v in owners.items()},
                input_task_difference_indices=[k for k, value in expected.items()
                    if scene_input[k*32:(k+1)*32] != value])


class TransferReader(PrimaryReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.group_transfer_ref, self.group_transfer_profile = io.document(PROFILE)
            p = self.group_transfer_profile
            io.require(self.group_transfer_ref['sha256'] == PROFILE_SHA and
                       p['original_profile'] == self.transfer_ref and
                       p['client'] == self.runtime_task_modules['client.dll']['module'],
                       'Frozen complete output publication proof required')
            for function in p['functions']:
                for ins in function['instructions']:
                    raw = bytes.fromhex(ins['bytes'])
                    io.require(read(self, self.client+int(ins['rva'], 16), len(raw)) == raw,
                               'Loaded ordered output publication code differs')
        except BaseException:
            self.close()
            raise

    def _pose_buffers(self, actor, state):
        primary = super()._pose_buffers(actor, state)
        p = self.group_transfer_profile
        group = primary['final_output_group']
        header = bytes.fromhex(primary['group_header_hex'])
        count, flags = struct.unpack_from('<iI', header)
        capacity = flags & 0x7fffffff
        io.require(1 <= count <= capacity <= 16, 'Bounded complete output group required')
        poses = group+8 if capacity <= p['inline_capacity'] else pointer(self, group+8)
        scene = actor['pawn']['scene']
        model = actor['pawn']['model_object']
        bones = actor['pawn']['bone_count']
        io.require(number(self, model+p['model_bone_count_offset'], 'i') == bones,
                   'Native bone channel count must match observed physical rig')
        map_count = number(self, model+self.transfer_profile['model_maps_count'], 'i')
        io.require(1 <= map_count <= 128, 'Bounded complete model mapping catalog required')
        map_data = pointer(self, model+self.transfer_profile['model_maps_data'])
        map_raw = read(self, map_data, map_count*self.transfer_profile['model_map_stride'])
        retained = [(map_data, map_raw)]
        maps = {}
        for i in range(map_count):
            slot = map_data+i*self.transfer_profile['model_map_stride']
            binding = struct.unpack_from('<Q', map_raw, i*self.transfer_profile['model_map_stride'])[0]
            if not binding:
                continue
            skeleton = pointer(self, binding)
            mapping_header = read(self, slot+8, 16)
            n, _, data = struct.unpack('<iIQ', mapping_header)
            io.require(n == bones and skeleton not in maps, 'Unique complete model mapping required')
            raw = read(self, data, n*4)
            maps[skeleton] = list(struct.unpack('<'+'i'*n, raw))
            retained.extend([(binding, struct.pack('<Q', skeleton)), (slot+8, mapping_header), (data, raw)])
        groups = []
        for i in range(count):
            pose = poses+i*p['pose_stride']
            raw = read(self, pose, p['pose_stride'])
            retained.append((pose, raw))
            skeleton, = struct.unpack_from('<Q', raw)
            initialized = struct.unpack_from('<I', raw, p['pose_state_offset'])[0] != 0
            item = dict(index=i, pose=pose, header_hex=raw.hex(), skeleton=skeleton,
                        initialized=initialized, mapping=maps.get(skeleton), task_local_hex=None)
            if initialized:
                n, _, data, allocation, _ = struct.unpack_from('<iIQII', raw, 8)
                io.require(1 <= n <= allocation <= 4096 and n == number(self, skeleton+8, 'i') <= 256,
                           'Complete initialized output transforms required')
                transforms = read(self, data, n*32)
                io.require(all(math.isfinite(v) for v in struct.unpack('<'+'f'*(n*8), transforms)),
                           'Finite complete output transforms required')
                retained.append((data, transforms))
                item.update(task_bone_count=n, task_local_hex=transforms.hex())
            groups.append(item)
        local = []
        for offset in (p['scene_input_descriptor'], p['scene_working_descriptor']):
            descriptor = read(self, scene+offset, 24)
            resource, data = struct.unpack_from('<QQ', descriptor)
            io.require(pointer(self, resource) == model, 'Exact scene-local model required')
            transforms = read(self, data, bones*32)
            retained.extend([(scene+offset, descriptor), (data, transforms)])
            local.append(transforms)
        comparison = compare_ordered_groups(groups, local[0])
        io.require(read(self, group, 16) == header and
                   pointer(self, state['system']+p['final_output_group']) == group and
                   all(read(self, address, len(raw)) == raw for address, raw in retained),
                   'Complete output publication buffers changed across paired reads')
        primary['ordered_output'] = dict(profile=self.group_transfer_ref, count=count, groups=groups,
            model_mapping_count=map_count, scene_input_hex=local[0].hex(), working_hex=local[1].hex(),
            **comparison, publication_time_qualified=False)
        return primary
