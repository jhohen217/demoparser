"""Diagnostic safety: preserve empty/unknown tasks and refuse mixed vectors."""
import struct
import unittest
import ast
import inspect

from .readonly_runtime_aim_tasks_2000946_v3 import task_vector, RuntimeTaskReader


class Memory:
    def __init__(self):
        self.data = {}
        self.calls = {}
        self.change = None

    def put(self, address, raw):
        self.data.update({address+i: value for i, value in enumerate(raw)})

    def read_bytes(self, address, size):
        self.calls[address] = self.calls.get(address, 0)+1
        if self.change == address and self.calls[address] == 2:
            return b'\xff'*size
        return bytes(self.data[address+i] for i in range(size))


class RuntimeTasks(unittest.TestCase):
    def setUp(self):
        self.memory = Memory()
        self.system, self.array, self.task, self.client = 0x10000, 0x20000, 0x30000, 0x100000
        self.profile = dict(vector_header_bytes=24, vector_count_offset=0, vector_data_offset=8,
                            maximum_tasks=64, client_image_size=0x20000, aim_vtable=0x1000,
                            aim_block_offset=0x70, aim_block_bytes=44)

    def header(self, count, data):
        self.memory.put(self.system, struct.pack('<iIQQ', count, 0, data, 0))

    def observe(self):
        return task_vector(self.memory, self.system, self.client, self.profile)

    def test_empty_vector_is_retained_without_dereferencing_null(self):
        self.header(0, 0)
        self.assertEqual(self.observe()['tasks'], [])

    def test_actual_aim_fields_and_raw_bytes_are_retained(self):
        self.header(1, self.array)
        self.memory.put(self.array, struct.pack('<Q', self.task))
        self.memory.put(self.task, struct.pack('<Q', self.client+self.profile['aim_vtable']))
        raw = struct.pack('<Iff', 123, -42.25, 16.5)+bytes(32)
        self.memory.put(self.task+0x70, raw)
        aim = self.observe()['tasks'][0]['aim']
        self.assertEqual((aim['yaw_degrees'], aim['pitch_degrees']), (-42.25, 16.5))
        self.assertEqual(aim['raw_hex'], raw.hex())

    def test_unknown_task_fields_are_not_read(self):
        self.header(1, self.array)
        self.memory.put(self.array, struct.pack('<Q', self.task))
        self.memory.put(self.task, struct.pack('<Q', self.client+0x2000))
        self.assertNotIn('aim', self.observe()['tasks'][0])

    def test_verified_server_implementation_is_recognized(self):
        self.header(1, self.array)
        self.memory.put(self.array, struct.pack('<Q', self.task))
        server_table = 0x800000
        self.memory.put(self.task, struct.pack('<Q', server_table))
        self.memory.put(self.task+0x70, struct.pack('<Iff', 0, -7.5, 2.)+bytes(32))
        self.profile['aim_bindings'] = [server_table]
        self.assertEqual(self.observe()['tasks'][0]['aim']['yaw_degrees'], -7.5)

    def test_changing_aim_is_refused(self):
        self.header(1, self.array)
        self.memory.put(self.array, struct.pack('<Q', self.task))
        self.memory.put(self.task, struct.pack('<Q', self.client+self.profile['aim_vtable']))
        self.memory.put(self.task+0x70, bytes(44))
        self.memory.change = self.task+0x70
        with self.assertRaisesRegex(ValueError, 'inputs changed across paired reads'):
            self.observe()

    def test_negative_or_excess_count_refused(self):
        for count in (-1, 65):
            self.header(count, self.array)
            with self.assertRaisesRegex(ValueError, 'count outside'):
                self.observe()

    def test_reallocated_vector_is_refused(self):
        self.header(0, 0)
        self.memory.change = self.system
        with self.assertRaisesRegex(ValueError, 'vector changed across paired reads'):
            self.observe()

    def test_reader_preserves_base_runtime_profile_cache_and_method(self):
        tree = ast.parse(inspect.getsource(RuntimeTaskReader))
        assigned = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
                    and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Name) and n.value.id == 'self'}
        self.assertFalse(assigned & {'runtime_ref', 'runtime_profile', 'runtime'})


if __name__ == '__main__':
    unittest.main()
