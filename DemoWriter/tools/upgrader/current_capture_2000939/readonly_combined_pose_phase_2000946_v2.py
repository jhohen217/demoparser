"""Keep the same data/coherence checks with one owned-handle check per bracket.

The process handle is retained throughout the observation and never reopened
by PID. ReadProcessMemory must still succeed in full for every read. Both
original incarnation/liveness checks run around the entire paired bracket;
an exit or changed handle therefore rejects the observation before return.
"""
import ctypes as C
from ctypes import wintypes as W

from .readonly_combined_pose_phase_2000946_v1 import CombinedReader as OriginalReader, PROFILES
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import number


class CombinedReader(OriginalReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.scene_phase_fields = {name:self.field('CGameSceneNode',name)
                for name in ('m_pParent','m_angAbsRotation','m_angRotation','m_nodeToWorld')}
            io.require(self.scene_phase_fields == dict(m_pParent=0x38,m_angAbsRotation=0xd4,
                       m_angRotation=0xb8,m_nodeToWorld=0x10), 'Loaded named scene-angle fields differ')
        except BaseException:
            self.close()
            raise

    def read_bytes(self, address, size):
        handle = getattr(self, '_phase_batch_handle', None)
        if handle is None:
            return super().read_bytes(address, size)
        io.require(self.handle == handle and type(address) is int and type(size) is int and
                   1 <= size <= 32768 and 0x10000 <= address <= 0x7fffffffffff-size,
                   'Bounded read through the retained owned handle required')
        raw = (C.c_ubyte*size)()
        got = C.c_size_t()
        io.require(self.kernel.ReadProcessMemory(handle, address, raw, size, C.byref(got)) and got.value == size,
                   f'Incomplete bracket read at {address:#x} size={size}')
        self.read_count += 1
        return bytes(raw)

    def _body_history(self, actor):
        result = super()._body_history(actor)
        result['procedural_eye']['scene_parent_raw'] = number(self,
            actor['pawn']['scene']+self.scene_phase_fields['m_pParent'], 'Q')
        result['procedural_eye']['loaded_scene_angle_fields'] = self.scene_phase_fields
        return result

    def _recipe_bracket(self, first):
        io.require(getattr(self, '_phase_batch_handle', None) is None, 'Nested owned-handle bracket refused')
        self.check_alive()
        handle = self.handle
        self._phase_batch_handle = handle
        try:
            actor = super()._recipe_bracket(first)
        finally:
            self._phase_batch_handle = None
            io.require(self.handle == handle, 'Owned handle changed inside observation bracket')
            self.check_alive()
        return dict(actor, graph_fields=dict(actor['graph_fields'], _owned_phase_read_bracket=dict(
            native_graph_member=False, retained_owned_handle=True, reopened_by_pid=False,
            incarnation_and_liveness_checked_before_and_after=True,
            original_recipe_pose_and_clock_checks_unchanged=True)))
