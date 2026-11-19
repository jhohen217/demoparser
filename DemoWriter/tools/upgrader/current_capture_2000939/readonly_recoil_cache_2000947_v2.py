"""Retain the owned handle across the unchanged complete recoil bracket.

Uses the existing combined-history reader's observation method: liveness and
incarnation checks surround the bracket; every bounded memory read must still
succeed in full. Original pose/recipe/cache/clock equality checks are unchanged.
"""
import ctypes as C

from .readonly_recoil_cache_2000947_v1 import RecoilCacheReader as OriginalReader
from ..current_capture_2000938 import destination_dockcase_v1 as io


class RecoilCacheReader(OriginalReader):
    def read_bytes(self, address, size):
        handle = getattr(self, '_recoil_batch_handle', None)
        if handle is None:
            return super().read_bytes(address, size)
        io.require(self.handle == handle and type(address) is int and type(size) is int
                   and 1 <= size <= 32768 and 0x10000 <= address <= 0x7fffffffffff-size,
                   'Bounded read through the retained owned handle required')
        raw = (C.c_ubyte*size)()
        got = C.c_size_t()
        io.require(self.kernel.ReadProcessMemory(handle, address, raw, size, C.byref(got)) and got.value == size,
                   f'Incomplete bracket read at {address:#x} size={size}')
        self.read_count += 1
        return bytes(raw)

    def _recipe_bracket(self, first):
        io.require(getattr(self, '_recoil_batch_handle', None) is None, 'Nested owned-handle bracket refused')
        self.check_alive()
        handle = self.handle
        self._recoil_batch_handle = handle
        try:
            actor = super()._recipe_bracket(first)
        finally:
            self._recoil_batch_handle = None
            io.require(self.handle == handle, 'Owned handle changed inside observation bracket')
            self.check_alive()
        return dict(actor, graph_fields=dict(actor['graph_fields'], _owned_recoil_read_bracket=dict(
            native_graph_member=False, retained_owned_handle=True, reopened_by_pid=False,
            incarnation_and_liveness_checked_before_and_after=True,
            original_recipe_pose_cache_and_clock_checks_unchanged=True)))
