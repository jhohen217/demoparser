"""Build a timing receiver from a 14055 original and a genuine target-build schema."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
from tempfile import NamedTemporaryFile

import cramjam
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import (
    demo_header, event_rows, legacy_build, needs_opening_adapter, normalize_opening, recorded_map, wire,
)
from augment_ag2_schema import graft as body_schema, sendtable
from augment_weapon_state_schema import graft as state_schema
from augment_weapon_timing_schema import graft as timing_schema
from rename_light_probe_field import rename as light_schema
from transplant_anim_tables import build as animation_tables


SCHEMA = 'source-timing-base.14055-14200.v1'
DEFAULT_REFERENCE = io.SCRATCH / 'knife-clock-evidence-14055-v2/control/source-control.dem'
REFERENCE_SHA = '18C350F20FE3866D2252E934491B1DF8185CD4419C2B1D6520EF5A7014EC1CE5'


def build_writer():
    """Build the indexed writer with the same fixed-width field encoders as this checkout."""
    default = io.SCRATCH / 'source-timing-writer-build-cache'
    cache = Path(os.environ.get('CARGO_TARGET_DIR', default)).resolve()
    io.require(cache.is_relative_to(io.SCRATCH.resolve()), 'Timing writer cache must be on Dockcase scratch')
    if cache == io.SCRATCH / 'source-timing-writer-target':
        cache = default
    cache.mkdir(parents=True, exist_ok=True)
    manifest = Path(__file__).resolve().parents[2] / 'Cargo.toml'
    subprocess.run(['cargo', 'build', '--locked', '--release', '--manifest-path', str(manifest),
                    '--target-dir', str(cache), '--bin', 'schedule-entity-fields-indexed'], check=True,
                   env={**os.environ, 'TEMP': str(cache), 'TMP': str(cache), 'CARGO_PROFILE_RELEASE_DEBUG': '0'})
    built, data = io.opened(cache / 'release/schedule-entity-fields-indexed.exe', keep=True)
    directory = io.SCRATCH / 'source-timing-writers' / built['sha256']
    directory.mkdir(parents=True, exist_ok=True)
    io.ordinary_path(directory, (io.SCRATCH,))
    output = directory / 'schedule-entity-fields-indexed.exe'
    if not output.exists():
        path = None
        try:
            with NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False) as stream:
                path = Path(stream.name)
                stream.write(data)
            try:
                output.hardlink_to(path)
            except FileExistsError:
                pass
        finally:
            if path is not None:
                path.unlink()
    pinned = io.pin(output)
    io.require(pinned['sha256'] == built['sha256'] and pinned['bytes'] == built['bytes'],
               'Published timing writer differs from the compiled tool')
    return pinned


def replace_schema(data, flat, protocol):
    output = bytearray(data[:16])
    offsets = {}
    replacements = []
    for pos, command, tick, payload, raw in wire.frames(data):
        offsets[pos] = len(output)
        kind = command & 63
        if kind in (1, 4):
            decoded = bytes(cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
            if kind == 4:
                decoded = wire.edit_field(decoded, 1, 2, lambda _: wire.encvar(len(flat)) + flat)
            else:
                decoded = wire.edit_field(decoded, 2, 0, lambda _: protocol)
            encoded = bytes(cramjam.snappy.compress_raw(decoded)) if command & 64 else decoded
            raw = wire.encvar(command) + wire.encvar(tick) + wire.encvar(len(encoded)) + encoded
            replacements.append(kind)
        output.extend(raw)
    io.require(replacements == [1, 4], 'Expected one header and one sendtable')
    for at in (8, 12):
        pos = struct.unpack_from('<I', data, at)[0]
        if pos:
            struct.pack_into('<I', output, at, offsets[pos])
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--target-reference', type=Path,
                        help='Genuine CS2 protocol 14200 / header build 10955 recording for schema and animation tables')
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    reference_path = args.target_reference or DEFAULT_REFERENCE
    io.require(reference_path.is_file(), 'Supply a genuine target demo with --target-reference')
    reference = pin_demo(reference_path)
    if args.target_reference is None:
        io.require(reference['sha256'] == REFERENCE_SHA, 'Installed default target reference changed')
    source = pin_demo(args.demo)
    data = args.demo.read_bytes()
    control = reference_path.read_bytes()
    target = demo_header(control)
    header = demo_header(data)
    io.require(legacy_build(header) and (target.get(2), target.get(13)) == (14200, 10955),
               'Source 14055/10231 and target 14200/10955 required')
    map_name = recorded_map(header)
    opening = None
    if needs_opening_adapter(data):
        data, opening = normalize_opening(data)
    flat, target_flat = sendtable(data)[0], sendtable(control)[0]
    for graft in (body_schema, state_schema, timing_schema):
        flat, _ = graft(flat, target_flat)
    flat, _ = light_schema(flat)
    data, proto = wire.convert(data, header[2], target[2])
    io.require(proto['protocols'] and set(proto['protocols']) == {header[2]}, 'Original server protocol missing')
    data, tables = animation_tables(data, control)
    result = replace_schema(data, flat, target[2])
    del data
    io.require(bytes(demo_header(result)[5]).decode('ascii') == map_name, 'Recorded map changed')
    args.out.mkdir()
    path = args.out / 'candidate.dem'
    with path.open('xb') as output:
        output.write(result)
    del result
    toolset = Toolset()
    reader = str(toolset.tool('demo-writer'))
    checks = {}
    for name, argv in [('structural', [reader, 'verify', str(path)]),
                       ('packet_roundtrip', [reader, 'roundtrip', '--limit', '100000000',
                                             '--include-full-packets', str(path)])]:
        proc = subprocess.run(argv, capture_output=True, timeout=300)
        log = args.out / (name + '.log')
        log.write_bytes(proc.stdout + proc.stderr)
        io.require(proc.returncode == 0, name + ' failed: ' + str(log))
        checks[name] = dict(command=argv, exit_code=proc.returncode, log=io.pin(log))
    events = event_rows(args.demo)
    io.require(events == event_rows(path), 'Source event order or values changed')
    io.require(pin_demo(args.demo) == source and pin_demo(reference_path) == reference, 'Build input changed')
    receipt = dict(schema=SCHEMA, producer=io.pin(__file__), source=source, target_reference=reference,
                   map_name=map_name, target_protocol=target[2], opening=opening, checks=checks,
                   animation_tables=tables['tables'], removed_animation_frames=proto['dropped_animation_frames'],
                   preserved_game_events=len(events), output=pin_demo(path), status='OFFLINE_CHECKED_CANDIDATE',
                   conversion_qualified=False, native_playback_qualified=False,
                   scope='Source weapon timing receiver. Body animation and rendered model fidelity need independent checks.')
    (args.out / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
