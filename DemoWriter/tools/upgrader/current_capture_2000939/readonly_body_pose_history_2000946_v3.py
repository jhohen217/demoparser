"""Observe the concrete AG2 pose history and current interpolation output.

No getter, allocator or interpolation method is called. Retain every active
record, but only the two newest transform buffers per mode in this diagnostic.
No mode is selected by similarity; complete history replay is not qualified.
"""
import hashlib
import math
from pathlib import Path
import struct

from .readonly_prediction_state_2000946_v1 import PredictionStateReader
from .readonly_recipe_epoch_2000946_v1 import CLOCK_KEYS
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer


PROFILE = Path(__file__).parents[1]/'profiles/body_pose_history_2000946_v1.json'
PROFILE_SHA = '60B4976CC5ECE60D0C4E16850CDDDB2A524809613BE50D28CAE386EF67262B32'


def layout(header):
    io.require(len(header) == 32, 'Exact native pose history header required')
    data, packed = struct.unpack_from('<QI', header)
    head, elements, count, capacity = packed & 63, packed >> 6 & 63, packed >> 13 & 63, packed >> 19 & 63
    io.require(elements == 1 and 0 <= count <= capacity <= 63 and
               (capacity > 0 and head < 2*capacity or not count and not capacity),
               'Bounded scalar pose snapshot ring required')
    delay = struct.unpack_from('<f', header, 24)[0]
    io.require(math.isfinite(delay), 'Finite native pose history delay required')
    return dict(data=data, packed=packed, head=head, elements=elements, count=count, capacity=capacity,
                bytes=capacity*72, delay_seconds=delay)


def records(header, raw):
    info = layout(header)
    io.require(len(raw) == info['bytes'], 'Complete pose history storage required')
    result = []
    for j in range(info['count']):
        physical = info['head']+j
        if physical >= info['capacity']:
            physical -= info['capacity']
        io.require(0 <= physical < info['capacity'], 'One-wrap native pose index required')
        record = raw[physical*8:(physical+1)*8]
        tick, slot = struct.unpack_from('<ih', record)
        io.require(0 <= slot < info['capacity'], 'Pose value slot outside native capacity')
        at = info['capacity']*8+slot*64
        result.append(dict(logical_index=j, physical_index=physical, value_slot=slot, tick=tick,
                           record_hex=record.hex(), value_hex=raw[at:at+64].hex()))
    return result


def digest(raw):
    return hashlib.sha256(raw).hexdigest().upper()


class HistoryReader(PredictionStateReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.body_history_ref, self.body_history_profile = io.document(PROFILE)
            p = self.body_history_profile
            io.require(self.body_history_ref['sha256'] == PROFILE_SHA and
                       p['client'] == io.pin(self.modules['client.dll']['path']),
                       'Frozen concrete body history proof required')
            for function in p['functions']:
                for ins in function['instructions']:
                    raw = bytes.fromhex(ins['bytes'])
                    io.require(read(self, self.client+int(ins['rva'], 16), len(raw)) == raw,
                               'Loaded pose history code differs')
        except BaseException:
            self.close()
            raise

    def _body_history(self, actor):
        p = self.body_history_profile
        scene = actor['pawn']['scene']
        model = actor['pawn']['model_object']
        bones = actor['pawn']['bone_count']
        interpolator = pointer(self, scene+p['interpolator_in_scene'])
        header = read(self, interpolator, 0x48)
        io.require(struct.unpack_from('<Q', header)[0] == self.client+p['vtable'],
                   'Exact concrete live AG2 pose interpolator required')
        io.require(struct.unpack_from('<QQ', header, p['snapshot_source_callback_in_interpolator']) ==
                   (scene, self.client+p['snapshot_source_callback']) and
                   struct.unpack_from('<QQ', header, p['snapshot_apply_callback_in_interpolator']) ==
                   (scene, self.client+p['snapshot_apply_callback']),
                   'Actual scene-bound source and apply callbacks required')
        contexts = struct.unpack_from('<Q', header, p['contexts_in_interpolator'])[0]
        retained = [(scene+p['interpolator_in_scene'], struct.pack('<Q', interpolator)), (interpolator, header)]
        resource_values = {}
        transform_values = {}
        def snapshot(value):
            io.require(len(value) >= 0x30, 'Complete pose snapshot descriptor required')
            resource, data = struct.unpack_from('<QQ', value)
            if not data:
                return dict(available=False, value_hex=value.hex())
            if resource and resource not in resource_values:
                resource_values[resource] = read(self, resource, 8)
                retained.append((resource, resource_values[resource]))
            io.require(resource and resource_values[resource] == struct.pack('<Q', model) and 1 <= bones <= 256,
                       'Snapshot must use the actual bounded body model')
            if data not in transform_values:
                transform_values[data] = read(self, data, bones*32)
                retained.append((data, transform_values[data]))
            transforms = transform_values[data]
            io.require(all(math.isfinite(v) for v in struct.unpack('<'+'f'*(bones*8), transforms)),
                       'Finite complete pose snapshot transforms required')
            return dict(available=True, value_hex=value.hex(), resource=resource, data=data,
                        transforms_hex=transforms.hex(), transform_sha256=digest(transforms))
        local = []
        for offset in (p['scene_input_descriptor'], p['scene_working_descriptor']):
            descriptor = read(self, scene+offset, 0x30)
            retained.append((scene+offset, descriptor))
            local.append(snapshot(descriptor))
        output = struct.unpack_from('<Q', header, p['output_pointer_in_interpolator'])[0]
        if output:
            raw = read(self, output, 64)
            retained.append((output, raw))
            cached = snapshot(raw)
        else:
            cached = dict(available=False)
        history = []
        for mode in range(2 if header[0x10] & 0x20 else 1):
            context = contexts+mode*p['context_stride']
            raw_header = read(self, context, 32)
            info = layout(raw_header)
            storage = read(self, info['data'], info['bytes']) if info['bytes'] else b''
            points = records(raw_header, storage)
            active_records = records(raw_header, storage)
            for index, point in enumerate(points):
                point['snapshot'] = (snapshot(bytes.fromhex(point['value_hex'])) if index < 2 else
                    dict(available=False, reason='transform_buffer_not_sampled_in_bounded_diagnostic'))
            retained.append((context, raw_header))
            second = read(self, info['data'], info['bytes']) if info['bytes'] else b''
            io.require(records(raw_header, second) == active_records, 'Active pose records changed across paired reads')
            history.append(dict(mode=mode, context=context, header_hex=raw_header.hex(), layout=info, entries=points, transform_buffers_observed=min(2, len(points))))
        io.require(all(read(self, address, len(raw)) == raw for address, raw in retained),
                   'Body pose history and scene buffers changed across paired reads')
        return dict(profile=self.body_history_ref, interpolator=interpolator, header_hex=header.hex(),
                    bone_count=bones, maximum_history_transform_buffers_per_mode=2, scene_input=local[0], working=local[1], cached_output=cached, histories=history,
                    cache_equals_scene_input=(cached['available'] and local[0]['available'] and
                        cached['transforms_hex'] == local[0]['transforms_hex']),
                    interpolation_mode_observed=False, presentation_time_qualified=False)

    def _recipe_bracket(self, first):
        before = self._body_history(first)
        actor = super()._recipe_bracket(first)
        after = self._body_history(actor)
        clock = self.clock()
        io.require(before == after and all(clock[k] == actor['raw_clock'][k] for k in CLOCK_KEYS),
                   'Body history/typed recipe/pose changed across paired reads')
        io.require('_observed_body_pose_history' not in actor['graph_fields'], 'Body history annotation collision')
        return dict(actor, graph_fields=dict(actor['graph_fields'], _observed_body_pose_history=dict(
            **before, two_pass_equal=True, native_task_inputs_observed=False)))
