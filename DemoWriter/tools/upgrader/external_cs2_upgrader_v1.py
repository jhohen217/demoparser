"""Use the pinned external converter with a clock-checked legacy opening adapter.

Writes a candidate and offline evidence. Native/visual qualification is separate.
"""
import argparse
import hashlib
import json
import mmap
import re
from pathlib import Path
import struct
import subprocess
import sys

from .current_capture_2000938 import destination_dockcase_v1 as io
from .dockcase_output_path_v1 import fresh_directory
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo,read_demo

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from tools import restore_probe as wire, source_weapon_events
import cramjam
from bitarray import bitarray

EXE_SHA = 'C69297F3332BBFC81A12E4B1FEF12B82FF15355A0F4B811746C32AC6CC414947'
R22_SHA = '0B21DFAEBA3FE50AB26F3F548D6D6B2DB8639627BEAE370D9930A628B8B180E8'


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


def payload(frame):
    return bytes(cramjam.snappy.decompress_raw(frame[3])) if frame[1] & 64 else frame[3]


def legacy_build(fields):
    return (fields.get(2), fields.get(13)) == (14055, 10231)


def demo_header(data):
    header = next((payload(frame) for frame in wire.frames(data) if frame[1] & ~64 == 1), b'')
    return {number: value for number, _, value, _ in wire.fields(header)}


def read_header(path):
    with Path(path).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        return demo_header(data)


def recorded_map(fields):
    name = fields.get(5)
    io.require(isinstance(name, bytes) and re.fullmatch(rb'[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*', name),
               'Expected a relative map name in the demo header')
    return name.decode('ascii')


def one_field(data, tag):
    values = [v for n, w, v, raw in wire.fields(data) if n == tag and w == 2]
    io.require(len(values) == 1, 'One length-delimited field required')
    return values[0]


def normalize_opening(data):
    rows = list(wire.frames(data))
    headers = [r for r in rows if r[1] & ~64 == 1]
    io.require(len(headers) == 1, 'Unique demo header required')
    header = {n: v for n, w, v, raw in wire.fields(payload(headers[0]))}
    io.require(legacy_build(header),
               'Opening adapter requires the tested 14055/10231 build')
    start_tick = header.get(15)
    io.require(type(start_tick) is int and start_tick > 0, 'Recorded source clock origin required')
    checkpoints = [r for r in rows if r[1] & ~64 == 13 and r[2] == 1]
    openings = [r for r in rows if r[1] & ~64 == 7 and r[2] == 0]
    io.require(len(checkpoints) == len(openings) == 1 and
               not any(r[1] & ~64 == 7 and r[2] == 1 for r in rows), 'Exact opening topology required')
    checkpoint = checkpoints[0]
    packet = one_field(payload(checkpoint), 2)
    snapshot = list(wire.messages(one_field(packet, 3)))
    io.require([m[0] for m in snapshot] == [4, 55], 'Opening snapshot must contain only tick and entities')
    opening = openings[0]
    old_packet = payload(opening)
    before = list(wire.messages(one_field(old_packet, 3)))
    io.require(set(m[0] for m in before) == {4, 55, 76, 207, 208}, 'Unexpected earlier-epoch message')
    events = [m for m in before if m[0] == 207]
    io.require(events, 'Opening game events required')
    tick = lambda msg: next(v for n, w, v, raw in wire.fields(msg[1]) if n == 1 and w == 0)
    old_tick = tick(next(m for m in before if m[0] == 4))
    new_tick = tick(snapshot[0])
    first = [r for r in rows if r[1] & ~64 == 7 and r[2] == 2]
    io.require(len(first) == 1, 'Unique first ordinary clip update required')
    next_ticks = [tick(m) for m in wire.messages(one_field(payload(first[0]), 3)) if m[0] == 4]
    io.require(old_tick < start_tick and new_tick == start_tick+1 and next_ticks == [start_tick+2],
               'Earlier warmup epoch and exact opening clock continuity required')
    bits = bitarray(endian='little')
    for msg in events + snapshot:
        bits.extend(msg[2])
    rebuilt = bits.tobytes()
    io.require([(m[0], m[1]) for m in wire.messages(rebuilt)] ==
               [(m[0], m[1]) for m in events + snapshot], 'Opening message readback failed')
    replacement = wire.edit_field(old_packet, 3, 2, lambda _: rebuilt)
    encoded = bytes(cramjam.snappy.compress_raw(replacement)) if opening[1] & 64 else replacement
    replacement_frame = wire.encvar(opening[1]) + wire.encvar(0) + wire.encvar(len(encoded)) + encoded
    out = bytearray(data[:16]); offsets = {}
    for frame in rows:
        offsets[frame[0]] = len(out)
        out.extend(replacement_frame if frame[0] == opening[0] else frame[4])
    for at in (8, 12):
        old_offset = struct.unpack_from('<I', data, at)[0]
        if old_offset:
            struct.pack_into('<I', out, at, offsets[old_offset])
    after = list(wire.frames(out))
    io.require(len(after) == len(rows) and all(a[1:3] == b[1:3] for a, b in zip(rows, after)) and
               all(a[4] == b[4] for a, b in zip(rows, after) if a[0] != opening[0]),
               'Only the opening packet may change; ticks/checkpoints must remain')
    return bytes(out), dict(changed_frames=1, preserved_frames=len(rows)-1, total_frames=len(rows),
                            preserved_opening_events=len(events), prior_server_tick=old_tick,
                            opening_server_tick=new_tick, checkpoint_tick=1,
                            source_unchanged=True, native_equivalence_proven=False)


def normalize_r22(data):
    io.require(sha(data) == R22_SHA, 'Opening adapter is qualified only for the exact r22 source')
    return normalize_opening(data)


def needs_opening_adapter(data):
    rows = list(wire.frames(data))
    headers = [r for r in rows if r[1] & ~64 == 1]
    if len(headers) != 1:
        return False
    header = {n: v for n, w, v, raw in wire.fields(payload(headers[0]))}
    if not legacy_build(header):
        return False
    zero = [r for r in rows if r[1] & ~64 == 7 and r[2] == 0]
    if len(zero) != 1 or not isinstance(header.get(15), int):
        return False
    ticks = [v for m in wire.messages(one_field(payload(zero[0]), 3)) if m[0] == 4
             for n, w, v, raw in wire.fields(m[1]) if n == 1 and w == 0]
    return len(ticks) == 1 and ticks[0] < header[15]


def event_rows(path):
    return [dict(tick=r['tick'], name=r['name'], keys=r['keys'])
            for r in source_weapon_events.read_events(path)]


def repair_class_baselines(original, parent, output, candidate):
    from .build_awp_subclass_trial_2000947_v1 import store
    from .derive_nuke_class_model_baseline_routes_v1 import derive
    from .repair_nuke_class_model_baselines_v1 import repair_routes

    output.mkdir()
    fixture = 'r22' if original['sha256'] == R22_SHA else 'independent'
    routes = derive(original['path'], parent, output, fixture)
    routes_path = output/'routes.json'
    ref = store(routes_path, routes)
    rows = routes['routes'][0]['mappings']
    if rows:
        repair_ref, report = repair_routes(routes_path, fixture, output/'repair')
        candidate.hardlink_to(Path(report['candidate']['path']))
    else:
        repair_ref = None
        candidate.hardlink_to(parent)
    return dict(routes=ref, repair=repair_ref, repaired_classes=len(rows), output=pin_demo(candidate))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--exe', type=Path, default=io.ROOT/'cs2-demo-upgrade-0.2.1.exe')
    parser.add_argument('--threads', type=int, default=4)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    io.require(1 <= args.threads <= 16, 'Bounded converter threads required')
    source, tool = pin_demo(args.demo), io.pin(args.exe)
    io.require(tool['sha256'] == EXE_SHA, 'Exact tested external converter required')
    toolset = Toolset()
    data = read_demo(args.demo)
    io.require(sha(data) == source['sha256'], 'Source changed')
    source_header = demo_header(data)
    map_name = recorded_map(source_header)
    repair_baselines = legacy_build(source_header)
    adapted, normalization = normalize_opening(data) if needs_opening_adapter(data) else (data, None)
    args.out.mkdir()
    prepared = args.out/'prepared.dem'
    converted = args.out/'converted.dem'
    weapons = args.out/'weapons.dem'
    candidate = args.out/'candidate.dem'
    map_candidate = args.out/'map-models.dem' if repair_baselines else candidate
    prepared.write_bytes(adapted)
    del data,adapted
    receipt = dict(schema='external-cs2-upgrade.v1', producer=io.pin(__file__), source=source, converter=tool,
                   map_name=map_name, normalization=normalization, prepared=pin_demo(prepared), status='PREPARED',
                   toolset=toolset.receipt(),
                   conversion_qualified=False, native_playback_qualified=False, promotion=False)
    def save():
        (args.out/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf8')
    save()
    command = [str(args.exe), 'upgrade', str(prepared), '-o', str(converted),
               '--threads', str(args.threads), '--full-check', '-v']
    with (args.out/'conversion.log').open('w', encoding='utf8') as stream:
        proc = subprocess.run(command, cwd=args.out, stdout=stream, stderr=subprocess.STDOUT, timeout=1200)
    receipt.update(command=command, exit_code=proc.returncode)
    if proc.returncode:
        receipt['status'] = 'CONVERTER_REJECTED'; save()
        raise ValueError('Converter refused input; see conversion.log')
    receipt['converter_output'] = pin_demo(converted)
    receipt['status']='CONVERTER_CHECKED';save()
    try:
        from .repair_inherited_weapon_models_v1 import repair
        model_ref, model_report = repair(converted,args.out/'models',weapons,toolset=toolset)
        receipt['weapon_models'] = dict(receipt=model_ref,writes=model_report['writes'],status=model_report['status'])
        receipt['status']='WEAPON_MODELS_CHECKED';save()
    except Exception:
        receipt['status'] = 'MODEL_REPAIR_FAILED'; save()
        raise
    try:
        io.require(recorded_map(read_header(weapons)) == map_name, 'Converter changed the recorded map')
        if map_name == 'de_nuke':
            from .repair_nuke_brush_models_v1 import repair as repair_brushes
            map_ref, map_report = repair_brushes(weapons, args.out/'map-models', map_candidate,
                Path(__file__).parent/'profiles/nuke_windows_2000943.json', toolset=toolset)
            receipt['map_models'] = dict(receipt=map_ref, writes=map_report['writes'], status=map_report['status'])
        else:
            map_candidate.hardlink_to(weapons)
            receipt['map_models'] = dict(map_name=map_name, writes=0, status='NO_MAP_SPECIFIC_BRUSH_RULE')
        receipt['status']='MAP_MODELS_CHECKED';save()
    except Exception:
        receipt['status']='MAP_MODEL_REPAIR_FAILED';save()
        raise
    if repair_baselines:
        baseline_candidate = args.out/'class-baselines.dem'
        try:
            receipt['class_model_baselines'] = repair_class_baselines(
                source, map_candidate, args.out/'class-model-baselines', baseline_candidate)
            receipt['status']='CLASS_MODEL_BASELINES_CHECKED';save()
        except Exception:
            receipt['status']='CLASS_MODEL_BASELINE_REPAIR_FAILED';save()
            raise
        try:
            from .repair_nuke_legacy_precache_v1 import repair_precache

            receipt['legacy_precache'] = repair_precache(
                baseline_candidate, candidate, args.out/'legacy-precache', toolset, map_name=map_name)
            receipt['status'] = 'LEGACY_PRECACHE_CHECKED';save()
        except Exception:
            receipt['status'] = 'LEGACY_PRECACHE_REPAIR_FAILED';save()
            raise
    receipt['output'] = pin_demo(candidate)
    old_events, new_events = event_rows(args.demo), event_rows(candidate)
    receipt['events'] = dict(source=len(old_events), candidate=len(new_events),
                            identical_order_and_values=old_events == new_events)
    writer = toolset.tool('demo-writer')
    receipt['structural_reader'] = io.pin(writer)
    for name, cmd in (
        ('structural', [str(writer), 'verify', str(candidate)]),
        ('packet_roundtrip', [str(writer), 'roundtrip', '--limit', '100000000', '--include-full-packets', str(candidate)]),
        ('light_probe_binding', [sys.executable, str(Path(__file__).with_name('validate_light_probe_binding_v1.py')),
                                 str(candidate), '--sha256', receipt['output']['sha256']])):
        audit = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        (args.out/(name+'.log')).write_text(audit.stdout+audit.stderr, encoding='utf8')
        receipt[name] = dict(exit_code=audit.returncode, command=cmd)
        save()
        if audit.returncode:
            receipt['status'] = 'OFFLINE_AUDIT_FAILED'; save()
            raise ValueError(name+' failed')
    io.require(pin_demo(args.demo) == source and io.pin(args.exe) == tool, 'Inputs changed during conversion')
    toolset.check_unchanged()
    receipt['status'] = 'OFFLINE_CHECKED_CANDIDATE' if old_events == new_events else 'EVENT_MISMATCH'
    receipt['limitations'] = 'External output targets protocol14155. Latest-build playback, rendering, bone accuracy, weapons, skins and broader inputs require independent qualification.'
    save()
    print(json.dumps(dict(receipt=io.pin(args.out/'receipt.json'), output=receipt['output'], status=receipt['status'])))
    return 0 if old_events == new_events else 1


if __name__ == '__main__':
    raise SystemExit(main())
