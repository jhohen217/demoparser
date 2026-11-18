"""Retain the native argument that controls the history's interpolation delay."""
from pathlib import Path
from .readonly_qangle_history_2000946_v1 import HistoryReader as RingReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, number

PROFILE = Path(__file__).parents[1]/'profiles/qangle_history_2000946_v2.json'


class HistoryReader(RingReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.qangle_delay_ref, self.qangle_delay_profile = io.document(PROFILE)
            p = self.qangle_delay_profile
            io.require(p['base_profile'] == self.qangle_history_ref and
                       io.pin(p['producer']['path']) == p['producer'] and
                       io.pin(p['base_producer']['path']) == p['base_producer'] and
                       self.modules['client.dll']['sha256'] == p['client']['sha256'], 'Bound current delay profile required')
            for span in p['witnesses']:
                raw = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(raw)) == raw, 'Loaded native delay/blend code differs')
        except BaseException:
            self.close()
            raise

    def _procedural_eye(self, actor):
        eye = super()._procedural_eye(actor)
        bypass = number(self, self.client+self.qangle_delay_profile['delay_bypass_global'], 'B')
        eye['history']['delay_profile'] = self.qangle_delay_ref
        eye['history']['delay_bypass_raw'] = bypass
        eye['history']['delay_bypassed'] = bypass != 0
        return eye
