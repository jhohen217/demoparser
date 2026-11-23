"""Reproduce r22's measured airborne crouch root and ground-branch repairs."""

import argparse
from pathlib import Path
import subprocess

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import R22_SHA, event_rows
from .numeric_report_io_v1 import document
from .reapply_verified_body_phase_v1 import verify_frames
from .score_r22_network_contact_v1 import paired_run


BUILD_SHA = '4204C60145D3250E600021930FEAEE2C20BB8E88640BF3C24962AF22D4FC25FE'
NATIVE_SHA = 'ACE878B91F488287EE95A5794D6DB28761A705C9BCCEAF8CB80912F3E451B581'


def same_bytes(left, right):
    return (left['sha256'], left['bytes']) == (right['sha256'], right['bytes'])


def apply_stage(step, source, output, flags, log):
    writer, schedule = step['writer'], step['schedule']
    io.require(all(io.pin(ref['path']) == ref for ref in (writer,schedule)), 'Measured stage inputs changed')
    run = subprocess.run([writer['path'], *flags, source['path'], schedule['path'], str(output)],
                         capture_output=True, timeout=180)
    log.write_bytes(run.stdout+run.stderr)
    run.check_returncode()
    actual = pin_demo(output)
    io.require(same_bytes(actual,step['output']), 'Rebuilt crouch stage differs from measured bytes')
    return actual


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build','native','source','receiver','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    build_ref, build = document(args.build)
    native_ref, evidence = document(args.native)
    source, receiver = pin_demo(args.source), pin_demo(args.receiver)
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    io.require(build_ref['sha256'] == BUILD_SHA and native_ref['sha256'] == NATIVE_SHA and
               source['sha256'] == R22_SHA and source == build['source'] and evidence['build'] == build_ref and
               client['sha256'] == CLIENT_SHA, 'Exact r22 crouch build and native comparison required')
    root_ref, root = document(build['root_offset']['path'])
    io.require(root_ref == build['root_offset'] and build['parent'] == root['output'] and root['source'] == source and
               same_bytes(receiver,root['input']) and pin_demo(build['output']['path']) == build['output'],
               'Reapply the tested bank-clock input before the crouch repair')
    observed_ref, observed = paired_run(Path(evidence['edited']['path']), build['output'], 1)
    measured = evidence['checks']
    io.require(observed_ref == evidence['edited'] and observed['selected_pawns'] == [143] and
               evidence['labels'] == 79 and all(measured[key] is True for key in ('crouch','root','bank','rejoin')),
               'Measured crouch, root and rejoin checks must pass on the reference output')
    args.out.mkdir()
    root_result = apply_stage(root,receiver,args.out/'root-offset.dem',['apply'],args.out/'root-offset.log')
    output = apply_stage(build,root_result,args.out/'candidate.dem',[],args.out/'ground-fade.log')
    targets = {(7,tick) for tick in range(6165,6173)}
    count = verify_frames(root['input']['path'],build['output']['path'],receiver['path'],targets,output['path'])
    events = event_rows(args.source)
    io.require(count == build['frame_count'] and event_rows(args.receiver) == event_rows(Path(output['path'])) == events
               and len(events) == build['events_preserved'] and all(pin_demo(ref['path']) == ref for ref in (source,receiver)),
               'Crouch repair must preserve the source and all game events')
    print(dump(args.out/'receipt.json',dict(schema='r22-verified-awp-crouch-fade-reapplication.v1',
        producer=io.pin(__file__),source=source,input=receiver,output=output,root_offset=root_ref,root_output=root_result,
        build=build_ref,native=native_ref,client=client,changed_frames=sorted(targets),frame_count=count,
        events_preserved=len(events),measured_checks=measured,complete_window_passed=evidence['all_checks'],promoted=False)))
    return 0
