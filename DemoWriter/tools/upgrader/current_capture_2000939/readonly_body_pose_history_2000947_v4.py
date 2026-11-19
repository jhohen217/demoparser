"""Observe stored native interpolation arguments and the paired physical pose."""
import math
from pathlib import Path
import struct

from .readonly_body_pose_history_2000947_v3 import HistoryReader as BufferReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer


PROFILE = Path(__file__).parents[1]/'profiles/body_pose_history_2000947_v2.json'
PROFILE_SHA = 'D726AB3B2FB0BBA9F57D636C71056BC38914778CCB6F7701B3322D01693D0A77'


def phase(selector_byte):
    selector = selector_byte & 7
    if selector & 4:
        selector -= 8
    result = selector+1
    io.require(result in (0, 1), 'Observed history selector is outside the bound interpolation phases')
    return result


class HistoryReader(BufferReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.body_clock_ref, self.body_clock_profile = io.document(PROFILE)
            p = self.body_clock_profile
            io.require(self.body_clock_ref['sha256'] == PROFILE_SHA and p['original_profile'] == self.body_history_ref,
                       'Exact native interpolation argument proof required')
            for function in p['functions']:
                for ins in function['instructions']:
                    raw = bytes.fromhex(ins['bytes'])
                    io.require(read(self, self.client+int(ins['rva'], 16), len(raw)) == raw,
                               'Loaded interpolation argument path differs')
            for table, slot, target in ((p['pawn_vtable'], p['pawn_interpolation_vslot'], p['pawn_interpolate']),
                                       (p['history_vtable'], p['history_interpolate_vslot'], p['history_interpolate']),
                                       (p['history_vtable'], p['phase_selector_vslot'], p['phase_selector_method'])):
                io.require(pointer(self, self.client+table+slot) == self.client+target,
                           'Actual interpolation virtual method differs')
        except BaseException:
            self.close()
            raise

    def _body_history(self, actor):
        p = self.body_clock_profile
        entity = actor['pawn_entity']
        io.require(pointer(self, entity) == self.client+p['pawn_vtable'], 'Actual observed pawn interpolation class required')
        raw = read(self, entity+p['last_interpolation_times_in_pawn'], 8)
        result = super()._body_history(actor)
        selected_phase = phase(bytes.fromhex(result['header_hex'])[p['selector_byte_in_history']])
        times = list(struct.unpack('<2f', raw))
        io.require(all(math.isfinite(t) for t in times) and
                   read(self, entity+p['last_interpolation_times_in_pawn'], 8) == raw,
                   'Native interpolation arguments changed across paired reads')
        result.update(interpolation_mode_observed=True,
            call_argument_observation=dict(profile=self.body_clock_ref, phase=selected_phase,
                stored_times_raw_hex=raw.hex(), stored_times=times, requested_time=times[selected_phase],
                delay_bypass_argument=p['delay_bypass_argument'], stored_before_evaluation=True,
                completion_fence_qualified=False),
            observed_actor_clock=actor['raw_clock'], physical_bone_order_sha256=actor['pawn']['bone_order_sha256'],
            physical_transforms_hex=b''.join(struct.pack('<8f', *v) for v in actor['pawn']['records']).hex())
        return result
