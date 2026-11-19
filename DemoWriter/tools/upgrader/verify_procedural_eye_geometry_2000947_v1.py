"""Recompute cached input selection and procedural geometry from retained bytes."""
import argparse
import json
import math
from pathlib import Path
import struct

from .numeric_report_io_v1 import document
from .current_capture_2000938 import destination_dockcase_v1 as io
from .port.port_client_static import Image
from .current_capture_2000939.procedural_eye_inputs_2000947_v1 import sample_mode, eye_geometry
PROFILE_SHA = '86D53AEA7CF7BC6CD7939D9AA9C4B0D12A273F15261059BE9361D33048FA8CAE'


def verify_row(row, profile, sentinel):
    eye = row['procedural_input']
    raw = bytes.fromhex(eye['raw_network_hex'])
    io.require(len(raw) == profile['network_bytes'], 'Complete retained network-angle block required')
    flags = raw[profile['flags_in_network']]
    mode = sample_mode(eye['selector'], eye['slot'], flags, raw[profile['sampling_enabled_in_network']])
    offset = 0 if mode is None else profile['cached_angles_in_network'][mode]
    selected = list(struct.unpack_from('<3f', raw, offset))
    direct = list(struct.unpack_from('<3f', raw))
    times = struct.unpack('<2f', bytes.fromhex(eye['sample_times_raw_hex']))
    cached = struct.unpack_from('<2f', raw, profile['cached_times_in_network'])
    requested = times[flags >> 7]
    current = mode is None or requested != sentinel and cached[mode] == requested
    io.require(mode == eye['sample_mode'] and flags == eye['flags'] and selected == eye['selected_angles'] and
               direct == eye['direct_network_angles'] == row['source_comparison']['native_direct_angles'] and
               requested == eye['requested_time'] and current == eye['selected_cache_time_matches_requested'],
               'Procedural eye selection differs from retained raw input bytes')
    expected = eye_geometry(selected, eye['parent_position'], eye['target_position'], profile['radius'])
    io.require(expected == eye['geometry'], 'Procedural geometry must recompute exactly')
    source = row['source_comparison']['source_angles']
    exact = struct.pack('<3f', *direct) == struct.pack('<3f', *source)
    io.require(exact == row['source_comparison']['f32_bit_exact'], 'Source/direct precision result differs')
    return dict(cache_time_matches=current, direct_source_exact=exact, geometry_error=expected['position_error'])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--audit', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    ar, audit = document(args.audit)
    io.require(audit['schema'] == 'native-procedural-eye-geometry-audit.v1' and audit['rows'], 'Complete procedural audit required')
    io.require(io.pin(audit['observation']['path']) == audit['observation'] and
               io.pin(audit['recipe_epochs']['path']) == audit['recipe_epochs'], 'Unchanged observation/recipe parents required')
    pr, profile = io.document(Path(audit['rows'][0]['procedural_input']['profile']['path']))
    io.require(pr['sha256'] == PROFILE_SHA and all(r['procedural_input']['profile'] == pr for r in audit['rows']),
               'One exact current native eye getter profile required')
    image = Image(Path(profile['client']['path']), profile['client']['sha256'])
    sentinel = struct.unpack('<f', image.read(profile['globals']['sampler_sentinel'], 4))[0]
    verified = [verify_row(r, profile, sentinel) for r in audit['rows']]
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase verification receipt required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    summary = dict(rows=len(verified), raw_cache_time_matches=sum(r['cache_time_matches'] for r in verified),
                   raw_direct_source_exact=sum(r['direct_source_exact'] for r in verified),
                   geometry_error_max=max(r['geometry_error'] for r in verified),
                   cached_angles_and_geometry_recomputed=True)
    result = dict(schema='procedural-eye-raw-verification.v1', producer=io.pin(__file__), audit=ar,
                  profile=pr, client=profile['client'], summary=summary,
                  getter_called=False, full_presentation_phase_qualified=False, conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
