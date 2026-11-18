"""Observe the actual native switches controlling extrapolation and Hermite."""
from pathlib import Path
from .readonly_qangle_history_2000946_v2 import HistoryReader as DelayReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number

PROFILE = Path(__file__).parents[1]/'profiles/qangle_history_2000946_v3.json'
PROFILE_SHA = '2F561B1D2909F4C997763A2F94FF1278EA25B8D1E5D39F19390A7256AC558233'


class HistoryReader(DelayReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.qangle_edge_ref, self.qangle_edge_profile = io.document(PROFILE)
            p = self.qangle_edge_profile
            io.require(self.qangle_edge_ref['sha256'] == PROFILE_SHA and p['delay_blend_profile'] == self.qangle_delay_ref,
                       'Exact bound native edge policy required')
            for span in p['witnesses']:
                raw = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(raw)) == raw, 'Loaded native edge policy differs')
        except BaseException:
            self.close()
            raise

    def _procedural_eye(self, actor):
        eye = super()._procedural_eye(actor)
        p = self.qangle_edge_profile
        eye['history'].update(edge_profile=self.qangle_edge_ref,
                              extrapolation_enabled_raw=number(self, self.client+p['extrapolation_global'], 'B'),
                              hermite_enabled_raw=number(self, self.client+p['hermite_global'], 'B'))
        return eye
