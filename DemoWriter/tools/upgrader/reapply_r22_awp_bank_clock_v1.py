"""Reapply r22's measured airborne AWP bank-clock repair to a compatible receiver."""

import argparse
from pathlib import Path
import subprocess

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


BUILD_SHA = '48F4EA388CD01E2A13DCD2623E72A7EA01F545463BDD14738DBAFC32764D4446'
EXACT_SHA = 'BCB12C95A58582F2AC38DDA5B42563E77DA3AD10312B499DE4E3083B6521E00B'
SWITCH, NEXT_JUMP = 6171, 6196
WINDOW = range(6152, 6239)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build', 'exact', 'source', 'receiver', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    build_ref, build = document(args.build)
    exact_ref, exact = document(args.exact)
    source, receiver = pin_demo(args.source), pin_demo(args.receiver)
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(build_ref['sha256'] == BUILD_SHA and exact_ref['sha256'] == EXACT_SHA and
               source['sha256'] == R22_SHA and source == build['source'] and exact['build'] == build_ref and
               client['sha256'] == CLIENT_SHA and build['switch'] == SWITCH and build['next_jump'] == NEXT_JUMP,
               'Exact r22 phase-only build and paired native pose evidence required')
    prior, repaired = build['parent'], build['candidate']
    io.require(all(pin_demo(ref['path']) == ref for ref in (prior, repaired)), 'Measured body inputs changed')
    for name, demo in (('parent', prior), ('edited', repaired)):
        native_ref, native = document(exact[name]['path'])
        io.require(native_ref == exact[name] and native['demo'] == demo and
                   native['modules']['client.dll']['sha256'] == CLIENT_SHA and
                   native['owned_process_closed'] and native['alias_removed'] and native['frames_saved'] == 0,
                   'Exact measured body pair must be retained')
    writer, schedule = build['writer'], build['schedule']
    io.require(all(io.pin(ref['path']) == ref for ref in (writer, schedule)), 'Tested writer or schedule changed')
    before, final = (read_demo(ref['path']) for ref in (prior, receiver))
    io.require(all(a[4] == b[4] for a, b in zip(wire.frames(before), wire.frames(final), strict=True)
                   if a[2] in WINDOW or b[2] in WINDOW),
               'Receiver changed packets used by the bank-clock pose comparison')
    targets = {(7, tick) for tick in range(SWITCH, NEXT_JUMP)}
    count = verify_frames(prior['path'], repaired['path'], receiver['path'], targets)
    args.out.mkdir()
    output = args.out/'candidate.dem'
    result = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                             receiver['path'], schedule['path'], str(output)], capture_output=True, timeout=180)
    log = args.out/'writer.log'
    log.write_bytes(result.stdout+result.stderr)
    result.check_returncode()
    io.require(verify_frames(prior['path'], repaired['path'], receiver['path'], targets, output) == count,
               'Bank-clock reapplication changed the packet count')
    queries = build['checks']['resident']
    tools = Toolset()
    for role, a, b in (('base', prior['path'], receiver['path']), ('edited', repaired['path'], str(output))):
        query = queries[role]['query']
        expected = queries[role]['fields']
        io.require(io.pin(query['path']) == query and
                   resident_rows(tools, a, query, expected) == resident_rows(tools, b, query, expected),
                   'Resident jump recipe differs from the measured input or output')
    events = event_rows(args.source)
    io.require(event_rows(args.receiver) == event_rows(output) == events and len(events) == build['checks']['events_preserved'],
               'r22 bank-clock reapplication changed source events')
    tools.check_unchanged()
    io.require(all(pin_demo(ref['path']) == ref for ref in (prior, repaired, source, receiver)) and
               all(io.pin(ref['path']) == ref for ref in (build_ref, exact_ref, writer, schedule, client)),
               'Bank-clock reapplication inputs changed')
    print(dump(args.out/'receipt.json', dict(schema='r22-verified-awp-bank-clock-reapplication.v1',
        producer=io.pin(__file__), source=source, input=receiver, output=pin_demo(output), build=build_ref,
        exact_native=exact_ref, client=client, writer_log=io.pin(log), changed_frames=sorted(targets),
        frame_count=count, events_preserved=len(events), target_native_qualified=False, promoted=False)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
