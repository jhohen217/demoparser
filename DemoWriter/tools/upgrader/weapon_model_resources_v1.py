"""Read current compiled weapon payloads and pre-playback manifest registration.

Payload CRC checks prove availability, not animation or rendering equivalence.
No VPK payloads or game files are written.
"""
import hashlib
import os
from pathlib import Path
import struct
import zlib

from .current_capture_2000938 import destination_dockcase_v1 as io
from tools import restore_probe as wire
import cramjam
from resource_manifest_codec import decode_manifest


def payload(frame):
    return bytes(cramjam.snappy.decompress_raw(frame[3])) if frame[1]&64 else frame[3]


def vpk_entries(data):
    io.require(len(data) >= 28, 'VPK header missing')
    magic, version, tree_size = struct.unpack_from('<III', data)
    io.require(magic == 0x55aa1234 and version == 2, 'Current VPK v2 directory required')
    at, limit, entries = 28, 28+tree_size, {}
    io.require(limit <= len(data), 'VPK tree extent invalid')

    def cstr():
        nonlocal at
        end = data.find(b'\0', at, limit)
        io.require(at < limit and end >= at, 'Unterminated VPK tree string')
        text = data[at:end].decode('utf8'); at = end+1
        return text

    while True:
        extension = cstr()
        if not extension:
            break
        while True:
            folder = cstr()
            if not folder:
                break
            while True:
                name = cstr()
                if not name:
                    break
                io.require(at+18 <= limit, 'VPK entry truncated')
                crc, preload, archive, offset, length, end = struct.unpack_from('<IHHIIH', data, at)
                at += 18
                io.require(end == 0xffff and at+preload <= limit, 'VPK entry/preload invalid')
                path = (folder+'/' if folder != ' ' else '')+name+'.'+extension
                io.require(path not in entries, 'Duplicate VPK path')
                entries[path] = dict(crc=crc, archive=archive, offset=offset, length=length,
                                     preload=data[at:at+preload])
                at += preload
    io.require(at == limit, 'Trailing VPK tree bytes')
    return entries, limit


def read_vpk_entry(vpk,data_start,entry):
    """Read one bounded CRC-checked entry without extracting its archive."""
    vpk=Path(vpk)
    archive = vpk if entry['archive'] == 0x7fff else vpk.with_name(f"pak01_{entry['archive']:03d}.vpk")
    io.ordinary_path(archive,(io.GAME,))
    offset=entry['offset']+(data_start if entry['archive']==0x7fff else 0)
    length=entry['length']
    io.require(0<=offset and 0<=length and length+len(entry['preload'])<=16*1024**2,'Bounded VPK payload required')
    with archive.open('rb') as stream:
        before=os.fstat(stream.fileno())
        io.require(offset+length<=before.st_size,'Payload extent outside archive')
        stream.seek(offset);raw=entry['preload']+stream.read(length)
        after=os.fstat(stream.fileno());current=archive.stat()
        fields=('st_dev','st_ino','st_size','st_mtime_ns')
        io.require(tuple(getattr(before,k) for k in fields)==tuple(getattr(after,k) for k in fields)==
                   tuple(getattr(current,k) for k in fields),'Archive changed during payload read')
    io.require(len(raw)==len(entry['preload'])+length and zlib.crc32(raw)&0xffffffff==entry['crc'],
               'Current resource payload CRC differs')
    proof=dict(archive=str(archive),offset=offset,archive_bytes=length,preload_bytes=len(entry['preload']),
               crc32=f"{entry['crc']:08X}",sha256=hashlib.sha256(raw).hexdigest().upper())
    return raw,proof


def verify_payloads(paths):
    paths = set(paths)
    io.require(paths and all(p.startswith('weapons/') and p.endswith('.vmdl_c') for p in paths),
               'Compiled weapon model paths required')
    vpk = io.GAME/'csgo/pak01_dir.vpk'
    vpk_ref = io.pin(vpk)
    entries, data_start = vpk_entries(vpk.read_bytes())
    io.require(paths <= entries.keys(), 'Current compiled weapon resource missing')
    checked = []
    for path in sorted(paths):
        entry = entries[path]
        _,proof=read_vpk_entry(vpk,data_start,entry)
        checked.append(dict(path=path,**proof))
    io.require(io.pin(vpk) == vpk_ref, 'VPK directory changed')
    return dict(vpk=vpk_ref, payloads=checked)


def manifest_paths_before_playback(data):
    found = {}
    for frame in wire.frames(data):
        kind = frame[1]&~64
        if kind in (7, 13):
            break
        if kind != 8:
            continue
        for number, wire_type, stream, _ in wire.fields(payload(frame)):
            if number != 3 or wire_type != 2:
                continue
            for message, body, _, _ in wire.messages(stream):
                tag = {8: 8, 9: 2, 40: 20}.get(message)
                if tag is None:
                    continue
                for field, field_wire, blob, _ in wire.fields(body):
                    if field != tag or field_wire != 2 or not blob:
                        continue
                    paths = set(decode_manifest(blob).paths())
                    for path in paths:
                        found.setdefault(path, dict(frame_offset=frame[0], tick=frame[2], message_type=message,
                                                    manifest_sha256=hashlib.sha256(blob).hexdigest().upper()))
    return found


def registered_before_playback(data, compiled_paths):
    wanted = {p.removesuffix('_c') for p in compiled_paths}
    registered = manifest_paths_before_playback(data)
    found = {path: registered[path] for path in wanted if path in registered}
    io.require(set(found) == wanted, 'Current models are not registered before playback: '+str(sorted(wanted-set(found))))
    return found


def discover_counterparts(data):
    registered = manifest_paths_before_playback(data)
    vpk = io.GAME/'csgo/pak01_dir.vpk'
    vpk_ref = io.pin(vpk)
    entries, _ = vpk_entries(vpk.read_bytes())
    candidates, mapping = {}, {}
    for path in sorted(registered):
        if not path.startswith('phase2/weapons/') or not path.endswith('.vmdl') or path+'_c' in entries:
            continue
        candidates[path+'_c'] = path
        if not path.endswith('_ag2.vmdl'):
            continue
        current = path.removeprefix('phase2/').removesuffix('_ag2.vmdl')+'.vmdl'
        if current in registered and current+'_c' in entries:
            mapping[path+'_c'] = current+'_c'
    io.require(io.pin(vpk) == vpk_ref, 'Current VPK directory changed')
    return candidates, mapping, registered
