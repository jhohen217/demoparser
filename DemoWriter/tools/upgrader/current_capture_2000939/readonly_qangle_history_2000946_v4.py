"""Bind both concrete QAngle selector branches before observing replay inputs."""
from pathlib import Path
from .readonly_qangle_history_2000946_v3 import HistoryReader as EdgeReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read

PROFILE = Path(__file__).parents[1]/'profiles/qangle_history_2000946_v4.json'
PROFILE_SHA = 'A50AB62694FC917FB8738C4B6CF93E54F1B03B477FD6A89F26F93183BCAFF626'


class HistoryReader(EdgeReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.qangle_branch_ref, p = io.document(PROFILE)
            io.require(self.qangle_branch_ref['sha256'] == PROFILE_SHA and p['edge_control_profile'] == self.qangle_edge_ref,
                       'Exact concrete QAngle branch proof required')
            for span in p['witnesses']:
                raw = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(raw)) == raw, 'Loaded concrete QAngle branch differs')
        except BaseException:
            self.close()
            raise

    def _procedural_eye(self, actor):
        eye = super()._procedural_eye(actor)
        eye['history']['qangle_branch_profile'] = self.qangle_branch_ref
        return eye
