"""Reapply the tested r22 airborne directional crouch and release fade."""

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
from .score_r22_network_contact_v1 import label_rows, paired_run


BUILD_SHA = 'CADDA830A4668970D3D12C67587618C68BD566698A940609DCF9D61915EA4E2C'
NATIVE_SHA = '81A53982BB0D85298DCE634AF69395FBC0575F7CC47A997F186036C6167D7716'
EDITED_TICKS = range(6165, 6194)
OBSERVED_TICKS = range(6160, 6239)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build', 'native', 'source', 'receiver', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    build_ref, build = document(args.build)
    native_ref, evidence = document(args.native)
    source, receiver = pin_demo(args.source), pin_demo(args.receiver)
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(build_ref['sha256'] == BUILD_SHA and native_ref['sha256'] == NATIVE_SHA
               and build['source'] == source and source['sha256'] == R22_SHA
               and evidence['build'] == build_ref and client['sha256'] == CLIENT_SHA,
               'Exact r22 directional repair and native evidence required')
    parent, measured = build['parent'], build['output']
    io.require(same_bytes(receiver, parent) and all(pin_demo(ref['path']) == ref for ref in (parent, measured)),
               'Reapply the measured r22 standing-gait repair before the directional fade')
    run_ref, run = paired_run(Path(evidence['edited']['path']), measured, 1)
    window, = (w for w in run['running_windows'] if w['paused_start_label'] == 6152)
    observed = label_rows(window, set(OBSERVED_TICKS), 13877391, 14107372)
    checks = evidence['checks']
    io.require(run_ref == evidence['edited'] and run['selected_pawns'] == [143]
               and len(observed) == evidence['labels'] and evidence['all_checks'] is True
               and checks and all(passed is True for passed in checks.values()),
               'The complete measured r22 airborne window must pass')

    args.out.mkdir()
    log = args.out/'direction-fade.log'
    output = apply_stage(build, receiver, args.out/'candidate.dem', [], log)
    targets = {(7, tick) for tick in EDITED_TICKS}
    count = verify_frames(parent['path'], measured['path'], receiver['path'], targets, output['path'])
    events = event_rows(args.source)
    io.require(count == build['frame_count'] and len(events) == build['events_preserved']
               and event_rows(args.receiver) == event_rows(Path(output['path'])) == events
               and all(pin_demo(ref['path']) == ref for ref in (source, receiver, parent, measured)),
               'The directional repair must preserve the source and all game events')
    print(dump(args.out/'receipt.json', dict(schema='r22-verified-awp-direction-fade-reapplication.v1',
        producer=io.pin(__file__), source=source, input=receiver, output=output, build=build_ref,
        native=native_ref, native_run=run_ref, client=client, writer_log=io.pin(log),
        changed_frames=sorted(targets), frame_count=count, events_preserved=len(events),
        measured_window=dict(pawn=143, first=OBSERVED_TICKS.start, last=OBSERVED_TICKS.stop-1, checks=checks),
        complete_window_passed=True, promoted=False)))
    return 0
