"""Paired read-only recoil cache observations in a retained owned process."""
import math
from pathlib import Path
import struct

from .readonly_recipe_epoch_2000947_v1 import RecipeEpochReader, CLOCK_KEYS
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer, number


EVALUATOR = io.SCRATCH/'aim-punch-evaluator-static-2000947-v1.json'
EVALUATOR_SHA = 'D8B6BC66A538299A2408DA7AB9976B649E3FABA2119239082D2F9196B6E88D74'
CLOCK = io.SCRATCH/'aim-punch-clock-static-2000947-v1.json'
CLOCK_SHA = '774FFA4F64E71203E5FEA622B97DFA978881038327DC0D8B3D3F40E0FADFEAE2'


def cache_layout(raw):
    io.require(len(raw) == 56, 'Complete recoil cache header required')
    tick, fraction = struct.unpack_from('<if', raw)
    angle, velocity = struct.unpack_from('<3f', raw, 8), struct.unpack_from('<3f', raw, 20)
    count, data, capacity, flags = struct.unpack_from('<i4xQii', raw, 32)
    io.require(0 <= count <= 129 and count <= capacity <= 512,
               'Bounded recoil integration cache required')
    io.require(all(math.isfinite(v) for v in (fraction, *angle, *velocity))
               and 0 <= fraction < 1, 'Finite normalized native cache inputs required')
    if count:
        io.require(0x10000 <= data <= 0x7fffffffffff-count*12 and data % 4 == 0,
                   'Bounded native recoil sample pointer required')
    return dict(tick=tick, fraction=fraction, base_angle=list(angle), base_velocity=list(velocity),
                count=count, data=data, capacity=capacity, allocation_flags=flags)


class RecoilCacheReader(RecipeEpochReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.recoil_ref, self.recoil = io.document(EVALUATOR)
            self.recoil_clock_ref, self.recoil_clock = io.document(CLOCK)
            io.require(self.recoil_ref['sha256'] == EVALUATOR_SHA
                       and self.recoil_clock_ref['sha256'] == CLOCK_SHA,
                       'Exact recoil static evidence required')
            for report in (self.recoil, self.recoil_clock):
                io.require(report['client']['sha256'] == self.modules['client.dll']['sha256'],
                           'Loaded recoil client differs')
                for function in report['functions'].values():
                    for ins in function['instructions']:
                        code = bytes.fromhex(ins['bytes'])
                        io.require(read(self, self.client+int(ins['rva'], 16), len(code)) == code,
                                   'Loaded recoil instruction differs')
            for ins in self.recoil['movement_callsite']:
                code = bytes.fromhex(ins['bytes'])
                io.require(read(self, self.client+int(ins['rva'], 16), len(code)) == code,
                           'Loaded recoil movement callsite differs')
        except BaseException:
            self.close()
            raise

    def _recoil_cache(self, actor):
        pawn = actor['pawn_entity']
        service = pointer(self, pawn+0x1598)
        raw = read(self, service, 0xe8)
        caches, retained = {}, [(service, raw)]
        for name, offset in (('predictable', 0x68), ('unpredictable', 0xb0)):
            header = raw[offset:offset+56]
            layout = cache_layout(header)
            samples = read(self, layout['data'], layout['count']*12) if layout['count'] else b''
            values = [list(struct.unpack_from('<3f', samples, i*12)) for i in range(layout['count'])]
            io.require(all(math.isfinite(v) for row in values for v in row), 'Finite native recoil cache samples required')
            if samples:
                retained.append((layout['data'], samples))
            caches[name] = dict(header_hex=header.hex(), **layout, samples=values, samples_hex=samples.hex())
        identity = pointer(self, pawn+0x10)
        world = number(self, identity+0x38, 'i')
        predictable = number(self, pawn+0x569, 'B')
        io.require(predictable in (0, 1), 'Native predictable boolean required')
        global_pointer = pointer(self, self.client+0x2223ad0)
        clock_raw = read(self, global_pointer+0x44, 16)
        tick = struct.unpack_from('<i', clock_raw)[0]
        fraction = struct.unpack_from('<f', clock_raw, 12)[0]
        io.require(math.isfinite(fraction) and 0 <= fraction < 1, 'Normalized global recoil fraction required')
        movement = pointer(self, pawn+0x1330)
        aim_raw = read(self, movement+0x3d4, 8)
        yaw, pitch = struct.unpack('<2f', aim_raw)
        io.require(math.isfinite(yaw) and math.isfinite(pitch), 'Finite movement animation angles required')
        retained.extend([(global_pointer+0x44, clock_raw), (movement+0x3d4, aim_raw)])
        io.require(pointer(self, pawn+0x1598) == service and pointer(self, pawn+0x10) == identity
                   and number(self, identity+0x38, 'i') == world and number(self, pawn+0x569, 'B') == predictable
                   and pointer(self, self.client+0x2223ad0) == global_pointer
                   and pointer(self, pawn+0x1330) == movement
                   and all(read(self, address, len(value)) == value for address, value in retained),
                   'Recoil cache/clock changed across paired reads')
        direct = predictable == 0 and world != 0
        return dict(evaluator_profile=self.recoil_ref, clock_profile=self.recoil_clock_ref,
            service=service, service_hex=raw.hex(), caches=caches,
            pawn_predictable=bool(predictable), owner_world_group_id=world,
            global_clock=dict(pointer=global_pointer, tick=tick, fraction=fraction, raw16_hex=clock_raw.hex()),
            selected_recoil_time=(dict(tick=tick+1, fraction=fraction) if direct else None),
            selected_recoil_time_branch_qualified=direct,
            movement_animation_angles=dict(pitch=pitch, yaw=yaw, raw8_hex=aim_raw.hex()),
            cache_completion_time_equals_sample_time_qualified=False,
            graph_evaluation_time_qualified=False, final_punch_qualified=False)

    def _recipe_bracket(self, first):
        before = self._recoil_cache(first)
        actor = super()._recipe_bracket(first)
        after = self._recoil_cache(actor)
        clock = self.clock()
        io.require(before == after and all(clock[k] == actor['raw_clock'][k] for k in CLOCK_KEYS),
                   'Recoil cache/pose changed across paired reads')
        io.require('_observed_recoil_cache' not in actor['graph_fields'], 'Recoil annotation collision')
        return dict(actor, graph_fields=dict(actor['graph_fields'], _observed_recoil_cache=dict(
            schema='paired-native-recoil-cache.2000947.v1', native_graph_member=False,
            **before, two_pass_equal=True)))
