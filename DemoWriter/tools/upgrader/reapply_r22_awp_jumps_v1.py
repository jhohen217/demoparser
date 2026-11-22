"""Carry r22's measured AWP jump repairs into a compatible timing output."""

import argparse
import struct
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import R22_SHA, event_rows, wire
from .numeric_report_io_v1 import document
from .reapply_verified_body_phase_v1 import verify_frames
from .reapply_verified_weapon_switch_v1 import resident_rows
from .score_r22_network_contact_v1 import paired_run


WINDOWS = ((3945, 4014), (6186, 6238))
REPAIRS = (range(3956, 4000), range(6196, 6200))
BUILD_PRODUCER = '8758505A9654DAE945AB996814103E94E860EFCE13573677CB6F29E8130DA54A'
NATIVE_PRODUCER = '5FA6F5BB29A9B81DF3BA7680DBD861BEB6496798A2FDA886E0781CE30C87AEF4'


def recompose(prior, repaired, receiver, targets):
    """Use exact measured packets and keep the receiver's remaining packet bytes."""
    merged = bytearray(receiver[:16])
    offsets = {}
    seen = set()
    window_packets = set()
    for before, body, timing in zip(*(wire.frames(demo) for demo in (prior, repaired, receiver)), strict=True):
        key = timing[1] & ~64, timing[2]
        io.require(all((f[1] & ~64, f[2]) == key for f in (before, body)), 'r22 packet envelopes differ')
        if key[0] in (7, 8, 13) and any(first <= key[1] <= last for first, last in WINDOWS):
            io.require(before[4] == timing[4], f'Timing edits overlap the measured pose at {key}')
            if key[0] == 7:
                window_packets.add(key[1])
        if before[4] != body[4]:
            io.require(key in targets and key not in seen, f'Unexpected body change at {key}')
            seen.add(key)
        offsets[timing[0]] = len(merged)
        merged.extend(body[4] if key in targets else timing[4])
    io.require(seen == targets and window_packets == {t for a, b in WINDOWS for t in range(a, b+1)},
               'Measured body repairs or surrounding packets are missing')
    for address in (8, 12):
        old = struct.unpack_from('<I', receiver, address)[0]
        if old:
            io.require(old in offsets, 'r22 header points outside the packet stream')
            struct.pack_into('<I', merged, address, offsets[old])
    return merged


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build', 'native', 'source', 'receiver', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    build_ref, build = document(args.build)
    evidence_ref, evidence = document(args.native)
    source = pin_demo(args.source)
    targets = {(7, tick) for window in REPAIRS for tick in window}
    for record, expected in ((build, BUILD_PRODUCER), (evidence, NATIVE_PRODUCER)):
        producer = record['producer']
        io.require(producer['sha256'] == expected and io.pin(producer['path']) == producer,
                   'Reviewed r22 jump evidence producer required')
    io.require(source['sha256'] == R22_SHA and source == build['source'] and
               build['schema'] == 'r22-combined-awp-jump-timing.v1' and
               build['all_frames_match_a_tested_input'] is True and build['promoted'] is False and
               [build['first_interval'], build['second_interval']] == [[[7, t] for t in w] for w in REPAIRS] and
               evidence['schema'] == 'r22-combined-awp-jump-pose.v1' and evidence['candidate'] == build_ref and
               evidence['all_checks'] is True and evidence['frames_saved'] == 0 and
               all(len(evidence[part]['checks']) == count and all(v is True for v in evidence[part]['checks'].values())
                   for part, count in (('early', 10), ('late', 8))),
               'Exact r22 build and complete native two-window pass required')
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(client['sha256'] == CLIENT_SHA, 'r22 jump evidence targets a different installed client')
    prior, repaired = build['base'], build['candidate']
    native_ref, native = paired_run(Path(evidence['native']['path']), repaired, 1, fixed_cadence=False)
    io.require(native_ref == evidence['native'] and native['selected_pawns'] == [143] and
               [w['paused_start_label'] for w in native['running_windows']] == [a for a, _ in WINDOWS] and
               all(w['timescale'] == .125 and w['paused_end_clock_matches_console'] and not w['sample_limit_reached']
                   for w in native['running_windows']), 'Exact passing r22 pose observation required')
    receiver = pin_demo(args.receiver)
    io.require(all(pin_demo(ref['path']) == ref for ref in (prior, repaired)), 'Measured r22 inputs changed')
    before, body, timing = (read_demo(ref['path']) for ref in (prior, repaired, receiver))
    data = recompose(before, body, timing, targets)
    args.out.mkdir()
    output = args.out/'candidate.dem'
    with output.open('xb') as stream:
        stream.write(data)
    count = verify_frames(prior['path'], repaired['path'], receiver['path'], targets, output)
    original_events = event_rows(args.source)
    io.require(count == 6587 and len(original_events) == build['events_preserved'] and
               event_rows(output) == event_rows(args.receiver) == original_events,
               'r22 jump composition changed packet count or game events')

    paths = [[9, 35], [9, 34], [9, 33]] + [[9, 32, i, 0] for i in range(16)] + [[9, 33, i] for i in range(96)]
    ticks = [tick for a, b in WINDOWS for tick in range(a, b+1)]
    query = dump(args.out/'body-readback.json', dict(queries=[
        dict(tick=tick, entity_id=143, class_id=38, serial=847, field_paths=paths) for tick in ticks]))
    tools = Toolset()
    expected = {(t, 143, 38, 847, tuple(path)) for t in ticks for path in paths}
    for witnessed, candidate in ((prior['path'], receiver['path']), (repaired['path'], str(output))):
        left = resident_rows(tools, witnessed, query, len(expected))
        right = resident_rows(tools, candidate, query, len(expected))
        io.require(left.keys() == expected and left == right,
                   'r22 receiver body state differs from its measured reference')
    tools.check_unchanged()
    io.require(all(pin_demo(ref['path']) == ref for ref in (source, prior, repaired, receiver)) and
               all(io.pin(ref['path']) == ref for ref in (build_ref, evidence_ref, native_ref, client, query)),
               'r22 source, receiver or evidence changed')
    print(dump(args.out/'receipt.json', dict(schema='r22-verified-awp-jump-reapplication.v1',
        producer=io.pin(__file__), source=source, input=receiver, output=pin_demo(output), build=build_ref,
        prior_native=evidence_ref, client=client, query=query, verified_resident_fields=len(expected),
        changed_frames=sorted(targets), frame_count=count, events_preserved=len(original_events),
        target_native_qualified=False, promoted=False)))
    return 0
