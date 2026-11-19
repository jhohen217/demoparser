"""Add paired, RTTI-bound GameRules clock inputs to the unchanged cache read."""
import struct

from .readonly_recoil_cache_2000947_v2 import RecoilCacheReader as PreviousReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer
from ..recoil_clock_values_2000947_v1 import nonpredictable_time


RULES = io.SCRATCH/'aim-punch-game-rules-clock-static-2000947-v1.json'
RULES_SHA = '9CCD3C79C06082BCB1FE8D173BF1250184C39105F8604DCC9FD61F8C62AEC6AE'


class RecoilCacheReader(PreviousReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.recoil_rules_ref, self.recoil_rules = io.document(RULES)
            io.require(self.recoil_rules_ref['sha256'] == RULES_SHA
                       and self.recoil_rules['client']['sha256'] == self.modules['client.dll']['sha256'],
                       'Exact loaded GameRules recoil-clock proof required')
            for function in self.recoil_rules['functions'].values():
                for ins in function['instructions']:
                    code = bytes.fromhex(ins['bytes'])
                    io.require(read(self, self.client+int(ins['rva'], 16), len(code)) == code,
                               'Loaded GameRules recoil clock differs')
        except BaseException:
            self.close()
            raise

    def _rules_clock(self):
        rules = pointer(self, self.client+0x2556e78)
        vtable = pointer(self, rules)
        target = pointer(self, vtable+0x210)
        io.require(vtable == self.client+0x1bae608 and target == self.client+0xb9d830,
                   'Actual RTTI-bound CS GameRules clock method required')
        raw = read(self, rules+0x30, 12)
        total, start, paused = struct.unpack_from('<iiB', raw)
        io.require(paused in (0, 1) and pointer(self, self.client+0x2556e78) == rules
                   and pointer(self, rules) == vtable and pointer(self, vtable+0x210) == target
                   and read(self, rules+0x30, 12) == raw, 'GameRules clock changed across paired reads')
        return dict(profile=self.recoil_rules_ref, pointer=rules, vtable=vtable, target=target,
                    raw12_hex=raw.hex(), total_paused_ticks=total, pause_start_tick=start,
                    game_paused=bool(paused), rules_present=True)

    def _recoil_cache(self, actor):
        before = self._rules_clock()
        result = super()._recoil_cache(actor)
        after = self._rules_clock()
        io.require(before == after and struct.unpack_from('<Q', bytes.fromhex(result['service_hex']), 0x38)[0]
                   == actor['pawn_entity'], 'Recoil service owner/GameRules changed across paired reads')
        selected = None
        if not result['pawn_predictable']:
            selected = nonpredictable_time(result['global_clock']['tick'], result['global_clock']['fraction'],
                world_group=result['owner_world_group_id'], total_paused_ticks=before['total_paused_ticks'],
                pause_start_tick=before['pause_start_tick'], game_paused=before['game_paused'], rules_present=True)
        return dict(result, game_rules_clock=before, selected_recoil_time=selected,
                    selected_recoil_time_branch_qualified=selected is not None,
                    packet_label_is_recoil_clock_qualified=False)
