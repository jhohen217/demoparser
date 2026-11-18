"""Diagnostic live task inputs beside resident recipes and physical bone caches.

Empty vectors are retained. Stable inputs and masks do not prove execution or
establish a bone timestamp. No engine calls or writes are performed.
"""
import math
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import struct

from .readonly_prediction_state_2000946_v1 import PredictionStateReader
from .readonly_pose_2000946_v1 import ModuleInfo
from .readonly_recipe_epoch_2000946_v1 import CLOCK_KEYS
from .readonly_animtask_context_2000946_v1 import PROFILE_SHA as CONTEXT_SHA
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer, number

PROFILE = Path(__file__).parents[1]/'profiles/runtime_aim_task_2000946_v1.json'
PROFILE_SHA = 'B8344ED36E289D994DFF8661397FC9273B929B6F10C66DDF3EF02EFC48EB7836'


def task_vector(memory, system, client, profile):
    """Bound and bracket the actual vector; never interpret unknown task fields."""
    header = read(memory, system, profile['vector_header_bytes'])
    count = struct.unpack_from('<i', header, profile['vector_count_offset'])[0]
    io.require(0 <= count <= profile['maximum_tasks'], 'Runtime task count outside bounded diagnostic')
    data = struct.unpack_from('<Q', header, profile['vector_data_offset'])[0]
    pointers = b''
    if count:
        io.require(0x10000 <= data <= 0x7fffffffffff-count*8 and data % 8 == 0,
                   'Runtime task vector pointer invalid')
        pointers = read(memory, data, count*8)
    tasks = []
    for index in range(count):
        address = struct.unpack_from('<Q', pointers, index*8)[0]
        io.require(0x10000 <= address <= 0x7fffffffffff-0x1f0 and address % 8 == 0,
                   'Runtime task object pointer invalid')
        vtable = pointer(memory, address)
        task = dict(index=index, address=address, vtable=vtable,
                    vtable_rva=vtable-client if client <= vtable < client+profile['client_image_size'] else None)
        if vtable in profile.get('aim_bindings', [client+profile['aim_vtable']]):
            raw = read(memory, address+profile['aim_block_offset'], profile['aim_block_bytes'])
            yaw, pitch = struct.unpack_from('<ff', raw, 4)
            task['aim'] = dict(raw_hex=raw.hex(), yaw_degrees=yaw if math.isfinite(yaw) else None,
                               pitch_degrees=pitch if math.isfinite(pitch) else None,
                               finite=math.isfinite(yaw) and math.isfinite(pitch))
            io.require(read(memory, address+profile['aim_block_offset'], len(raw)) == raw,
                       'Runtime task inputs changed across paired reads')
        tasks.append(task)
    io.require(read(memory, system, len(header)) == header and
               (not count or read(memory, data, len(pointers)) == pointers) and
               all(number(memory, t['address'], 'Q') == t['vtable'] for t in tasks),
               'Runtime task vector changed across paired reads')
    return dict(system=system, header_hex=header.hex(), count=count, data=data,
                pointers_hex=pointers.hex(), tasks=tasks)


class RuntimeTaskReader(PredictionStateReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.runtime_task_ref, self.runtime_task_profile = io.document(PROFILE)
            p = self.runtime_task_profile
            io.require(self.runtime_task_ref['sha256'] == PROFILE_SHA and
                       self.modules['client.dll']['sha256'] == p['client']['sha256'],
                       'Exact loaded runtime task profile required')
            context_ref, context = io.document(Path(p['context_profile']['path']))
            io.require(context_ref == p['context_profile'] and context_ref['sha256'] == CONTEXT_SHA,
                       'Exact task context dependency required')
            for span in p['spans']+context['witnesses']:
                code = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(code)) == code,
                           'Loaded runtime task instruction witness differs')
            io.require(pointer(self, self.client+p['aim_vtable']+0x30) == self.client+p['aim_deserializer'],
                       'Loaded Aim deserializer vtable differs')
            self.body_offset = self.field('C_BaseEntity', 'm_CBodyComponent')
            self.runtime_task_module_ref, module_profile = io.document(
                PROFILE.with_name('runtime_aim_modules_2000946_v1.json'))
            io.require(self.runtime_task_module_ref['sha256'] ==
                       '84CBC492EA5E4E97A3D889877F91E2CB76A7D5E304A1F36826EC50CA42E92873',
                       'Exact shared runtime task implementations required')
            expected = {Path(m['module']['path']).name.lower(): m for m in module_profile['modules']}
            modules = (W.HMODULE*2048)()
            needed = W.DWORD()
            io.require(self.kernel.K32EnumProcessModulesEx(self.handle, modules, C.sizeof(modules),
                       C.byref(needed), 3) and needed.value <= C.sizeof(modules), 'Bounded task module enumeration required')
            self.runtime_task_modules = {}
            for module in modules[:needed.value//C.sizeof(W.HMODULE)]:
                name = C.create_unicode_buffer(32768)
                io.require(self.kernel.K32GetModuleFileNameExW(self.handle, module, name, len(name)),
                           'Task module path unavailable')
                path = Path(name.value)
                if path.name.lower() not in expected:
                    continue
                declaration = expected[path.name.lower()]
                info = ModuleInfo()
                io.require(self.kernel.K32GetModuleInformation(self.handle, module, C.byref(info), C.sizeof(info)) and
                           io.pin(path) == declaration['module'] and info.size == declaration['image_size'] and
                           path.name.lower() not in self.runtime_task_modules,
                           'Exact unique loaded task module required')
                for span in declaration['spans']:
                    code = bytes.fromhex(span['bytes'])
                    io.require(read(self, info.base+int(span['rva'], 16), len(code)) == code,
                               'Loaded shared task input witness differs')
                table = info.base+declaration['aim_vtable']
                io.require(pointer(self, table+0x30) == info.base+declaration['aim_deserializer'],
                           'Loaded shared Aim deserializer binding differs')
                self.runtime_task_modules[path.name.lower()] = dict(base=info.base, **declaration)
            io.require('client.dll' in self.runtime_task_modules, 'Current client task implementation required')
            self.runtime_task_profile = dict(p, aim_bindings=[m['base']+m['aim_vtable']
                                            for m in self.runtime_task_modules.values()])
        except BaseException:
            self.close()
            raise

    def _runtime_state(self, actor):
        p = self.runtime_task_profile
        body = pointer(self, actor['pawn_entity']+self.body_offset)
        controller = body+p['controller_in_body_component']
        instance = pointer(self, controller+p['graph_instance_in_controller'])
        system = pointer(self, instance+p['task_system_in_graph_instance'])
        scene = actor['pawn']['scene']
        io.require(pointer(self, actor['pawn_entity']+0x330) == scene and
                   pointer(self, scene+0x30) == actor['pawn_entity'] and
                   pointer(self, scene+0x1c0) == actor['pawn']['array'],
                   'Runtime task primary bone cache identity differs')
        state = task_vector(self, system, self.client, p)
        state.update(body_component=body, controller=controller, graph_instance=instance,
                     scene=scene, bone_array=actor['pawn']['array'],
                     mutex_raw_hex=read(self, scene+p['mutex_offset'], p['mutex_bytes']).hex(),
                     masks_raw_hex=read(self, scene+p['mask_offset'], p['mask_bytes']).hex())
        return state

    def _recipe_bracket(self, first):
        before = self._runtime_state(first)
        actor = super()._recipe_bracket(first)
        after = self._runtime_state(actor)
        clock = self.clock()
        io.require(before == after and all(clock[k] == actor['raw_clock'][k] for k in CLOCK_KEYS),
                   'Runtime tasks/pose changed across paired reads')
        io.require('_observed_runtime_tasks' not in actor['graph_fields'], 'Runtime task annotation collision')
        return dict(actor, graph_fields=dict(actor['graph_fields'], _observed_runtime_tasks=dict(
            schema='paired-runtime-task-inputs.2000946.v1', native_graph_member=False,
            profile=self.runtime_task_ref, module_profile=self.runtime_task_module_ref,
            loaded_task_modules=self.runtime_task_modules, **before, two_pass_equal=True,
            runtime_task_execution_proved=False, bone_completion_timestamp_qualified=False)))
