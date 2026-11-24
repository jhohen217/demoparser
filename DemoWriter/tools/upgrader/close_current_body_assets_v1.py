"""Close a receiver's animation asset table using installed secondary skeletons."""

from pathlib import Path
import struct

from bitarray import bitarray
import cramjam

from replace_instancebaseline import Entry, TableFormat, decode_entries, encode_entries
from replace_resource_manifest_paths import _encode_network_message
from transplant_anim_tables import selected_tables, table_name

from .current_capture_2000938 import destination_dockcase_v1 as io
from .external_cs2_upgrader_v1 import one_field, payload, wire
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


ASSET_TABLE = b'AnimAssetData'
WEAPON_SKELETON = 'animation/skeletons/weapons/'


def installed_rows(proof):
    vpk = io.GAME / 'csgo/pak01_dir.vpk'
    installed, data = io.opened(vpk, keep=True)
    reference = proof['installed_vpk']
    io.require(proof['schema'] == 'r22-installed-secondary-skeleton-rows.v1' and
               Path(reference['path']) == vpk, 'Reviewed installed skeleton table required')
    entries, start = vpk_entries(data)
    rows = {}
    for row in proof['rows']:
        key = row['key']
        io.require(key.startswith(WEAPON_SKELETON) and key.endswith('.vnmskel') and key not in rows,
                   'Unique installed weapon skeleton path required')
        _, resource = read_vpk_entry(vpk, start, entries[key+'_c'])
        expected = row['resource']
        matches = resource == expected if installed == reference else resource['sha256'] == expected['sha256']
        io.require(matches and row['matches_legacy'] is True,
                   'Installed skeleton resource differs from its verified table entry')
        value = bytes.fromhex(row['userdata_hex'])
        io.require(len(value) >= 12 and value[:4] == b'\1\0\0\0', 'Skeleton bone table required')
        count = int.from_bytes(value[4:8], 'little')
        names = value[8:].split(b'\0')
        io.require(count > 0 and all(names[:count]) and names[count:] == [b''] * 5,
                   'Malformed skeleton bone table')
        rows[key] = value
    io.require(len(rows) == proof['total'] == proof['identical'] and rows and
               io.pin(vpk) == installed, 'Incomplete or changed skeleton table')
    return rows


def length_field(tag, value):
    return wire.encvar((tag << 3) | 2) + wire.encvar(len(value)) + value


def extend_asset_create(message, before, additions):
    scalars = {number: value for number, kind, value, _ in wire.fields(message) if kind == 0}
    fmt = TableFormat(bool(scalars.get(3)), scalars.get(5, 0), scalars.get(6, 0), bool(scalars.get(10)))
    count, compressed, extent = scalars[2], bool(scalars.get(9)), scalars.get(8)
    raw, = [value for number, kind, value, _ in wire.fields(message) if (number, kind) == (7, 2)]
    if compressed:
        raw = bytes(cramjam.snappy.decompress_raw(raw))
    io.require(extent is None or extent == len(raw), 'Animation asset table size differs')
    entries = decode_entries(fmt, raw, count)
    io.require([(row.index, row.key.decode('ascii'), row.value.hex()) for row in entries] ==
               [(row['index'], row['key'], row['userdata_hex']) for row in before],
               'The animation asset sign-on entries differ from the opening table')
    entries.extend(Entry(count+i, key.encode('ascii'), value, len(value)*8, False)
                   for i, (key, value) in enumerate(additions.items()))
    rebuilt = encode_entries(fmt, entries)
    io.require(decode_entries(fmt, rebuilt, len(entries)) == entries, 'Asset table did not round-trip')
    encoded = bytes(cramjam.snappy.compress_raw(rebuilt)) if compressed else rebuilt
    message = wire.edit_field(message, 2, 0, lambda _: len(entries))
    message = wire.edit_field(message, 7, 2, lambda _: encoded)
    return message if extent is None else wire.edit_field(message, 8, 0, lambda _: len(rebuilt))


def extend_signon(document, before, additions):
    def update_stream(stream):
        source = bitarray(endian='little')
        source.frombytes(stream)
        output = bitarray(endian='little')
        bits_used = updated = 0
        for kind, message, bits, _ in wire.messages(stream):
            bits_used += len(bits)
            if kind == 44 and table_name(message) == ASSET_TABLE:
                bits = _encode_network_message(kind, extend_asset_create(message, before, additions))
                updated += 1
            output.extend(bits)
        if not updated:
            return stream
        io.require(updated == 1 and 0 <= len(source)-bits_used <= 8, 'Unexpected asset sign-on stream layout')
        output.extend(source[bits_used:])
        return output.tobytes()

    return wire.edit_field(document, 3, 2, update_stream)


def extend_snapshot(document, initial, suffix):
    result = bytearray()
    count = 0
    for number, kind, table, raw in wire.fields(document):
        if (number, kind) == (1, 2) and table_name(table) == ASSET_TABLE:
            io.require(table == initial[ASSET_TABLE], 'Snapshot asset rows differ from the opening table')
            raw = length_field(1, table+suffix)
            count += 1
        result.extend(raw)
    io.require(count <= 1, 'Duplicate animation asset snapshot table')
    if count == 0:
        result.extend(length_field(1, initial[b'AnimTaskTypes']))
        result.extend(length_field(1, initial[ASSET_TABLE]+suffix))
    return bytes(result)


def verify_static_asset_table(data):
    tables = []
    created = 0
    for frame in wire.frames(data):
        kind = frame[1] & ~64
        if kind not in (7, 8, 13):
            continue
        packet = payload(frame)
        if kind == 13:
            packet = one_field(packet, 2)
        stream = next((value for tag, kind, value, _ in wire.fields(packet) if (tag, kind) == (3, 2)), b'')
        for message_type, message, _, _ in wire.messages(stream):
            if message_type == 51:
                io.require(ASSET_TABLE not in tables, 'Animation asset table is cleared during playback')
                tables.clear()
            elif message_type == 44:
                name = table_name(message)
                tables.append(name)
                if name == ASSET_TABLE:
                    io.require(kind == 8, 'Animation asset table must be created in sign-on')
                    created += 1
            elif message_type == 45:
                table_id = next((value for tag, kind, value, _ in wire.fields(message)
                                 if (tag, kind) == (1, 0)), 0)
                io.require(table_id < len(tables) and tables[table_id] != ASSET_TABLE,
                           'Asset closure requires a stable animation table across playback')
    io.require(created == 1, 'Exactly one animation asset create required')


def close_assets(data, skeletons, checkpoints):
    verify_static_asset_table(data)
    initial = selected_tables(data)
    before = []
    for tag, kind, item, _ in wire.fields(initial[ASSET_TABLE]):
        if (tag, kind) == (2, 2):
            before.append(dict(index=len(before), key=one_field(item, 1).decode('ascii'),
                               userdata_hex=one_field(item, 2).hex()))
    known = {row['key']: row['userdata_hex'] for row in before}
    io.require(len(known) == len(before) and all(
        key in skeletons and skeletons[key].hex() == value
        for key, value in known.items() if key.startswith(WEAPON_SKELETON)),
        'Opening skeleton entries differ from installed assets')
    additions = {key: value for key, value in skeletons.items() if key not in known}
    io.require(additions, 'Receiver already contains the installed skeleton entries')
    suffix = b''.join(length_field(2, length_field(1, key.encode('ascii')) + length_field(2, value))
                      for key, value in additions.items())

    def snapshot(document):
        return extend_snapshot(document, initial, suffix)

    output = bytearray(data[:16])
    positions, changes = {}, []
    for frame in wire.frames(data):
        offset, command, label, _, raw = frame
        positions[offset] = len(output)
        kind = command & ~64
        if kind in (6, 8, 13):
            old = payload(frame)
            if kind == 6:
                new = snapshot(old)
            elif kind == 8:
                new = extend_signon(old, before, additions)
            else:
                new = wire.edit_field(old, 1, 2, snapshot)
            if new != old:
                encoded = bytes(cramjam.snappy.compress_raw(new)) if command & 64 else new
                raw = wire.encvar(command) + wire.encvar(label) + wire.encvar(len(encoded)) + encoded
                changes.append([kind, label])
        output.extend(raw)
    for offset in (8, 12):
        old_offset = struct.unpack_from('<I', data, offset)[0]
        if old_offset:
            struct.pack_into('<I', output, offset, positions[old_offset])
    io.require([label for kind, label in changes if kind == 13] == checkpoints,
               'Asset closure must reach every checked checkpoint')
    return bytes(output), changes, list(additions)
