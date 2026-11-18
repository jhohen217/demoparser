"""Retain active native QAngle history entries with their original timestamps."""
import math
from pathlib import Path
import struct

from .readonly_procedural_eye_2000946_v2 import ProceduralEyeReader as EyeReader
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer

PROFILE = Path(__file__).parents[1]/'profiles/qangle_history_2000946_v1.json'
PROFILE_SHA = 'B5101D7D5525F188C1C66D64DC40A31326A41313C9D29D86F1CA7CB3232673DF'


def layout(header):
    io.require(len(header) == 32, 'Exact native history context required')
    data, packed = struct.unpack_from('<QI', header)
    head, elements, count, capacity = packed & 63, (packed >> 6) & 63, (packed >> 13) & 63, (packed >> 19) & 63
    io.require(elements == 1 and 0 <= count <= capacity <= 63 and
               (capacity > 0 and head < 2*capacity or not count and not capacity), 'Bounded scalar QAngle ring required')
    return dict(data=data, packed=packed, head=head, elements=elements, count=count, capacity=capacity,
                bytes=capacity*20, delay_seconds=struct.unpack_from('<f', header, 24)[0])


def entries(header, raw):
    info = layout(header)
    io.require(len(raw) == info['bytes'], 'Complete bounded QAngle history storage required')
    result = []
    for index in range(info['count']):
        physical = info['head']+index
        if physical >= info['capacity']:
            physical -= info['capacity']
        # Native rings maintain the encoded head within one capacity. A second
        # subtraction would conceal an unsupported encoding rather than bind it.
        io.require(0 <= physical < info['capacity'], 'Native history index outside capacity')
        record = raw[physical*8:physical*8+8]
        tick, slot = struct.unpack_from('<ih', record)
        io.require(0 <= slot < info['capacity'], 'Native angle value slot outside capacity')
        value = raw[info['capacity']*8+slot*12:info['capacity']*8+(slot+1)*12]
        angles = list(struct.unpack('<3f', value))
        io.require(all(math.isfinite(x) and abs(x) <= 720 for x in angles), 'Finite active QAngle history values required')
        result.append(dict(logical_index=index, physical_index=physical, tick=tick, seconds=tick/64,
                           value_slot=slot, record_hex=record.hex(), value_hex=value.hex(), angles=angles))
    return result


class HistoryReader(EyeReader):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            self.qangle_history_ref, self.qangle_history_profile = io.document(PROFILE)
            p = self.qangle_history_profile
            io.require(self.qangle_history_ref['sha256'] == PROFILE_SHA and
                       self.modules['client.dll']['sha256'] == p['client']['sha256'], 'Exact QAngle history profile required')
            for span in p['witnesses']:
                code = bytes.fromhex(span['bytes'])
                io.require(read(self, self.client+int(span['rva'], 16), len(code)) == code,
                           'Loaded QAngle history witness differs')
        except BaseException:
            self.close()
            raise

    def _procedural_eye(self, actor):
        eye = super()._procedural_eye(actor)
        p = self.qangle_history_profile
        network = actor['pawn_entity']+self.procedural_eye_profile['eye_field']['offset']
        interpolator = network+p['interpolator_in_network']
        io.require(pointer(self, interpolator) == self.client+p['vtable'], 'Actual scalar QAngle interpolator required')
        mode = eye['sample_mode']
        history = dict(profile=self.qangle_history_ref, interpolator=interpolator, mode=mode, available=False)
        if mode is not None:
            contexts = pointer(self, interpolator+p['contexts_in_interpolator'])
            context = contexts+mode*p['mode_context_stride']
            header = read(self, context, p['header_bytes'])
            info = layout(header)
            raw = read(self, info['data'], info['bytes']) if info['bytes'] else b''
            values = entries(header, raw)
            second = read(self, info['data'], info['bytes']) if info['bytes'] else b''
            io.require(read(self, context, len(header)) == header and entries(header, second) == values and
                       pointer(self, interpolator+p['contexts_in_interpolator']) == contexts,
                       'QAngle history changed across paired reads')
            history.update(available=True, contexts=contexts, context=context, header_hex=header.hex(),
                           layout=info, entries=values, active_entries_two_pass_equal=True,
                           unused_storage_retained=False, source_time_correspondence_qualified=False)
        eye['history'] = history
        return eye
