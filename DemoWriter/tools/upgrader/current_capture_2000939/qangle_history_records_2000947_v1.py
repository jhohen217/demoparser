"""Unchanged pure input/ring helpers for the current light collector."""
import math
import struct
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..readonly_scene_metadata_v1 import read, pointer, number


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
