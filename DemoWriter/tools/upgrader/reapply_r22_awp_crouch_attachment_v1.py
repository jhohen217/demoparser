"""Keep the held AWP attached during the measured r22 crouch root transition."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import R22_SHA, event_rows
from .numeric_report_io_v1 import document
from .reapply_r22_awp_crouch_fade_v1 import apply_stage, same_bytes
from .reapply_verified_body_phase_v1 import verify_frames
from .score_r22_network_contact_v1 import paired_run


BUILD_SHA = '4202F37A8BF8E6DA304EAA116E93FC250476F971E6ABE939593073FACF666FE6'
NATIVE_SHAS = {
    2: 'F36E5E04A49B08B8A6DA7B87ADA06C5884E36E76D684C8B481997C5CC2A4D030',
    4: 'C5E9D8FDEE2205058B2445A72B1B29F3DE088D800BBE0BEB1159942B356D19A5',
}
EDITED_TICKS = (6166, 6167)
OBSERVED_TICKS = range(6160, 6239)


def checked_comparison(path, build_ref, parent, measured, frames_per_tick):
    evidence_ref, evidence = document(path)
    io.require(evidence_ref['sha256'] == NATIVE_SHAS[frames_per_tick] and evidence['build'] == build_ref
               and evidence['all_checks'] is True and all(v is True for v in evidence['checks'].values()),
               'Matching r22 weapon attachment evidence required at each cadence')
    for name, demo in (('parent', parent), ('edited', measured)):
        ref, run = paired_run(Path(evidence[name]['path']), demo, 1)
        window, = (w for w in run['running_windows'] if w['paused_start_label'] == 6152)
        control = window['frame_time_control']
        io.require(ref == evidence[name] and run['selected_pawns'] == [143] and control['restored']
                   and control['actual'] == control['requested'] == 1 / (64 * frames_per_tick)
                   and window['timescale'] == .125 and window['paused_end_clock_matches_console'],
                   'Fixed-cadence r22 attachment run differs from the comparison')
    io.require([(row['label'], row['frame']) for row in evidence['rows']]
               == [(tick, i) for tick in OBSERVED_TICKS for i in range(frames_per_tick)],
               'Every measured r22 label must contain the full frame sequence')
    return dict(evidence=evidence_ref, frames_per_tick=frames_per_tick,
                peak_before=evidence['peak_before'], peak_after=evidence['peak_after'],
                peak_limit=evidence['peak_limit'], checks=evidence['checks'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build', 'native', 'fine', 'source', 'receiver', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    build_ref, build = document(args.build)
    source, receiver = pin_demo(args.source), pin_demo(args.receiver)
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(build_ref['sha256'] == BUILD_SHA and build['source'] == source and source['sha256'] == R22_SHA
               and client['sha256'] == CLIENT_SHA and (build['first'], build['rejoin']) == EDITED_TICKS,
               'Exact r22 attachment repair and installed client required')
    parent, measured = build['parent'], build['output']
    io.require(same_bytes(receiver, parent) and all(pin_demo(ref['path']) == ref for ref in (parent, measured)),
               'Reapply the measured directional fade before the weapon attachment repair')
    observations = [checked_comparison(path, build_ref, parent, measured, frames)
                    for path, frames in ((args.native, 2), (args.fine, 4))]

    args.out.mkdir()
    log = args.out/'attachment-writer.log'
    output = apply_stage(build, receiver, args.out/'candidate.dem', ['apply'], log)
    targets = {(7, tick) for tick in EDITED_TICKS}
    count = verify_frames(parent['path'], measured['path'], receiver['path'], targets, output['path'])
    events = event_rows(args.source)
    io.require(count == build['frame_count'] and len(events) == build['events_preserved']
               and event_rows(args.receiver) == event_rows(Path(output['path'])) == events
               and all(pin_demo(ref['path']) == ref for ref in (source, receiver, parent, measured)),
               'The attachment repair must preserve the source and all events')
    print(dump(args.out/'receipt.json', dict(schema='r22-verified-awp-crouch-attachment-reapplication.v1',
        producer=io.pin(__file__), source=source, input=receiver, output=output, build=build_ref,
        client=client, writer_log=io.pin(log), changed_frames=sorted(targets), frame_count=count,
        events_preserved=len(events), observed_ticks=len(OBSERVED_TICKS), observations=observations, promoted=False)))
    return 0
