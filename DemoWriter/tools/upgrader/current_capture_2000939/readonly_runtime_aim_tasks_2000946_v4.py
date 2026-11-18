"""Retain task status bytes without claiming their reset or bone epoch."""
from pathlib import Path
import struct

from .readonly_runtime_aim_tasks_2000946_v3 import RuntimeTaskReader as InputReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read


PROFILE = Path(__file__).parents[1]/'profiles/runtime_task_status_2000946_v1.json'


class RuntimeTaskReader(InputReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.task_status_ref, self.task_status_profile = io.document(PROFILE)
            io.require(self.task_status_ref['sha256'] ==
                       'B09A6C0FCF46FC4B7B797B8F83B5B85CDE4EA9383B82A7DA0F732511D2C880E9',
                       'Exact task execution status witnesses required')
            for module in self.task_status_profile['modules']:
                loaded = self.runtime_task_modules.get(module['name'])
                if loaded is None:
                    continue
                io.require(loaded['module'] == module['module'], 'Task status module differs')
                for span in module['witnesses']:
                    raw = bytes.fromhex(span['bytes'])
                    io.require(read(self, loaded['base']+int(span['rva'], 16), len(raw)) == raw,
                               'Loaded task status instruction differs')
        except BaseException:
            self.close()
            raise

    def _runtime_state(self, actor):
        state = super()._runtime_state(actor)
        profile = self.task_status_profile
        for task in state['tasks']:
            raw = read(self, task['address'], profile['header_bytes'])
            io.require(struct.unpack_from('<Q', raw)[0] == task['vtable'] and
                       read(self, task['address'], len(raw)) == raw,
                       'Runtime task header changed across paired reads')
            task.update(header_hex=raw.hex(), execute_skip_flag_raw=raw[profile['flag_offset']],
                        execute_flag_reset_qualified=False)
        io.require(read(self, state['system'], len(bytes.fromhex(state['header_hex']))).hex() == state['header_hex'] and
                   (not state['count'] or read(self, state['data'], state['count']*8).hex() == state['pointers_hex']),
                   'Runtime task status vector changed across paired reads')
        state['status_profile'] = self.task_status_ref
        return state
