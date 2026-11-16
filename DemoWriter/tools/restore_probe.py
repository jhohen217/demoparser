"""Experimental, wire-preserving CS2 compatibility probe; playback is required.

Dependencies: cramjam, bitarray. Never overwrites the source or an existing output.
Changing a protocol gate does not translate entity or animation schemas.
"""
import argparse
import collections
import hashlib
import json
import pathlib
import struct

import cramjam
from bitarray import bitarray
from bitarray.util import ba2int, int2ba


def varint(data, pos):
    result = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            raise ValueError('Truncated varint')
        b = data[pos]
        pos += 1
        result |= (b & 127) << shift
        if b < 128:
            return result, pos
    raise ValueError('Oversized varint')


def encvar(n):
    out = bytearray()
    while n > 127:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def fields(data):
    pos = 0
    while pos < len(data):
        start = pos
        key, pos = varint(data, pos)
        wire = key & 7
        value_start = pos
        if wire == 0:
            value, pos = varint(data, pos)
        elif wire == 2:
            size, pos = varint(data, pos)
            value_start = pos
            value = data[pos:pos + size]
            pos += size
        elif wire in (1, 5):
            pos += 8 if wire == 1 else 4
            value = data[value_start:pos]
        else:
            raise ValueError(f'Unsupported protobuf wire type {wire}')
        if not key >> 3 or pos > len(data):
            raise ValueError('Invalid protobuf field')
        yield key >> 3, wire, value, data[start:pos]


def edit_field(data, number, wire_type, transform):
    out = bytearray()
    count = 0
    for num, wire, value, raw in fields(data):
        if num == number:
            if wire != wire_type:
                raise ValueError('Unexpected wire type')
            count += 1
            new = transform(value)
            if new != value:
                raw = encvar(num * 8 + wire)
                raw += encvar(new) if wire == 0 else encvar(len(new)) + new
        out.extend(raw)
    if count != 1:
        raise ValueError(f'Expected exactly one field {number}, found {count}')
    return bytes(out)


def messages(data):
    bits = bitarray(endian='little')
    bits.frombytes(data)
    pos = 0

    def read(n):
        nonlocal pos
        if pos + n > len(bits):
            raise ValueError('Truncated bitstream')
        value = ba2int(bits[pos:pos + n])
        pos += n
        return value

    while len(bits) - pos > 8:
        start = pos
        typ = read(6)
        selector = typ & 48
        if selector:
            typ = (typ & 15) | (read({16: 4, 32: 8, 48: 28}[selector]) << 4)
        size = 0
        for shift in range(0, 35, 7):
            b = read(8)
            size |= (b & 127) << shift
            if b < 128:
                break
        else:
            raise ValueError('Oversized message size')
        head_end = pos
        end = pos + size * 8
        if end > len(bits):
            raise ValueError('Truncated message')
        payload = bits[pos:end].tobytes()
        pos = end
        yield typ, payload, bits[start:end], bits[start:head_end]


def frames(data):
    if data[:8] != b'PBDEMS2\0' or len(data) < 16:
        raise ValueError('Not a Source 2 demo')
    pos = 16
    while pos < len(data):
        start = pos
        cmd, pos = varint(data, pos)
        tick, pos = varint(data, pos)
        size, pos = varint(data, pos)
        end = pos + size
        if end > len(data):
            raise ValueError('Truncated demo frame')
        yield start, cmd, tick, data[pos:end], data[start:end]
        pos = end


def convert(data, source_protocol=None, target_protocol=None, drop_animation=False):
    census = collections.Counter()
    changes = []
    protocols = []
    offsets = {}
    out = bytearray(data[:16])
    frame_count = 0
    dropped = 0

    def packet(stream):
        rebuilt = bitarray(endian='little')
        changed = False
        before = list(messages(stream))
        for typ, payload, raw, header in before:
            census[typ] += 1
            if typ == 40:
                def protocol(value):
                    protocols.append(value)
                    if target_protocol is None:
                        return value
                    if value != source_protocol:
                        raise ValueError(f'Expected protocol {source_protocol}, got {value}')
                    return target_protocol
                new = edit_field(payload, 1, 0, protocol)
                if new != payload:
                    # Protocol-only experiments retain the message's original bit header.
                    if len(new) != len(payload):
                        raise ValueError('Protocol patch changes payload length')
                    rebuilt.extend(header)
                    newbits = bitarray(endian='little')
                    newbits.frombytes(new)
                    rebuilt.extend(newbits)
                    changed = True
                    continue
            rebuilt.extend(raw)
        if not changed:
            return stream
        result = rebuilt.tobytes()
        after = list(messages(result))
        if len(before) != len(after):
            raise ValueError('Message count changed')
        for a, b in zip(before, after):
            if a[0] != b[0] or (a[0] != 40 and a[2] != b[2]):
                raise ValueError('Unrelated message changed')
        return result

    for start, cmd, tick, payload, raw in frames(data):
        offsets[start] = len(out)
        frame_count += 1
        kind = cmd & ~64
        if drop_animation and kind in (16, 17):
            dropped += 1
            continue
        if kind in (7, 8, 13):
            decoded = bytes(cramjam.snappy.decompress_raw(payload)) if cmd & 64 else payload
            if kind == 13:
                changed = edit_field(decoded, 2, 2, lambda p: edit_field(p, 3, 2, packet))
            else:
                changed = edit_field(decoded, 3, 2, packet)
            if changed != decoded:
                encoded = bytes(cramjam.snappy.compress_raw(changed)) if cmd & 64 else changed
                raw = encvar(cmd) + encvar(tick) + encvar(len(encoded)) + encoded
                changes.append({'frame': frame_count - 1, 'tick': tick, 'command': kind})
        out.extend(raw)
    for loc in (8, 12):
        old = struct.unpack_from('<I', data, loc)[0]
        if old:
            struct.pack_into('<I', out, loc, offsets[old])
    check = list(frames(out))
    assert len(check) == frame_count - dropped
    for loc, expected in ((8, 2), (12, 15)):
        offset = struct.unpack_from('<I', out, loc)[0]
        if offset:
            assert any(f[0] == offset and f[1] & ~64 == expected for f in check)
    return bytes(out), {'frames': frame_count, 'dropped_animation_frames': dropped,
                        'protocols': protocols, 'changed_frames': changes,
                        'message_counts': dict(sorted(census.items()))}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source', type=pathlib.Path)
    ap.add_argument('--output', type=pathlib.Path)
    ap.add_argument('--source-protocol', type=int)
    ap.add_argument('--target-protocol', type=int)
    ap.add_argument('--drop-animation', action='store_true', help='Diagnostic only: omit recorded animation frames')
    args = ap.parse_args()
    if args.target_protocol is not None and (args.source_protocol is None or args.output is None):
        ap.error('Protocol patch requires --source-protocol and --output')
    data = args.source.read_bytes()
    result, report = convert(data, args.source_protocol, args.target_protocol, args.drop_animation)
    report.update(source=str(args.source), source_sha256=hashlib.sha256(data).hexdigest(),
                  output_sha256=hashlib.sha256(result).hexdigest(),
                  warning='Experimental gate patch only; no cross-build fidelity claim.')
    if args.output:
        with args.output.open('xb') as f:
            f.write(result)
    print(json.dumps(report, indent=2))
