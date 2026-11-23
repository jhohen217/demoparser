"""Apply the native-tested airborne root fade and held-weapon correction."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .build_airborne_crouch_offset_probe_v1 import WRITER_SHA
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document
from .reapply_r22_awp_crouch_fade_v1 import apply_stage, same_bytes
from .reapply_verified_body_phase_v1 import verify_frames
from .score_r22_network_contact_v1 import label_rows, paired_run


REVIEWED_CASES = {
    'FDC5BB0354782DDE992E18D28316D885430680AB1722C3411865EB4FC90F8D4C':
        '8B4C68668DB1D10A8934EDC015FC820B9D341C275AF50462850295FD16841CA2',
    '03BFC699743926A7E5066D2150CD0D5DAF185FDE99D219AA8097B0CA09EF4F2D':
        '0CD4CA7A2E61FA1F62B237C7142626A842F500E8007CE04D3E8A2DB55D7FAC2F',
}
COHORT_SCHEMA = 'reviewed-independent-airborne-crouch-build.v1'
GATES = {'peak_world_root', 'attachment', 'attachment_angle', 'joint_steps', 'restored_world_root'}
AK_MODEL = 'weapons/models/ak47/weapon_rif_ak47.vmdl'


def checked_pair(build_ref, build, evidence_ref, evidence):
    """Bind the scored comparison to both owned runs and their exact held actor."""
    io.require(REVIEWED_CASES.get(build_ref['sha256']) == evidence_ref['sha256']
               and evidence['build'] == build_ref and evidence['all_checks'] is True
               and set(evidence['checks']) == GATES and all(v is True for v in evidence['checks'].values()),
               'Reviewed native airborne root and attachment comparison required')
    baseline_ref, baseline = document(build['baseline']['path'])
    plan_ref, plan = document(baseline['plan']['path'])
    edge = plan['entry']['edge']
    io.require(baseline_ref == build['baseline'] and plan_ref == baseline['plan']
               and plan['source'] == build['original'] and plan['output'] == build['input']
               and plan['entry']['source_exact_seed_and_weapon'] and plan['entry']['candidate_exact_seed_and_weapon']
               and plan['entry']['source'][1]['cls'] == 'CAK47'
               and plan['entry']['candidate'][1]['cls'] == 'CAK47'
               and build['first'] == edge['tick'] + 1 and build['last'] == build['first'] + 6
               and evidence['parent'] == baseline['native'],
               'Exact airborne source edge and stable held weapon required')
    first, last = plan['label_range']
    labels = set(range(first, last+1))
    io.require(first < edge['takeoff'] < build['first'] <= build['last'] < last
               and len(labels) == evidence['matched_labels'], 'Paired capture must cover the edit and restore')
    for role, key in (('parent','input'), ('trial','output')):
        ref, run = paired_run(Path(evidence[role]['path']), build[key], 1)
        window, = run['running_windows']
        io.require(ref == evidence[role] and window['paused_start_label'] == plan['start'],
                   'Incomplete airborne comparison run')
        label_rows(window, labels, plan['seed_wire'], edge['weapon'], weapon_model=AK_MODEL)
    return dict(pawn=plan['pawn'], weapon=edge['weapon'], crouch=edge['tick'], first=first, last=last,
                frames_per_label=2, checks=evidence['checks'],
                world_root_before=evidence['world_root_before'], world_root_after=evidence['world_root_after'],
                maximum_cache_gap_gain=evidence['maximum_cache_gap_gain'])


def checked_cohort(build_ref, build, evidence_ref, evidence):
    """Bind every reviewed crouch, including the separately timed origin rise."""
    io.require(REVIEWED_CASES.get(build_ref['sha256']) == evidence_ref['sha256']
               and evidence['schema'] == 'reviewed-independent-airborne-crouch-evidence.v1'
               and evidence['build'] == build_ref and evidence['passed'] == 14
               and evidence['frames_saved'] == 0 and evidence['promoted'] is False,
               'Reviewed independent crouch cohort evidence required')
    retained = {}
    for role in ('scope', 'original_wire', 'shifted_wire', 'ordinary', 'phase'):
        ref, retained[role] = document(evidence[role]['path'])
        io.require(ref == evidence[role], f'Independent crouch evidence changed for {role}')
    ordinary, phase = retained['ordinary'], retained['phase']
    early = phase['results']['early']
    measured = {row['crouch'] for row in ordinary['cases']}
    onset = early['first_rise_label']
    expected = [row['edge']['tick'] for row in retained['scope']['cases']]
    io.require(ordinary['build'] == build['variant']
               and ordinary['total'] == ordinary['passed'] == len(measured) == 13
               and all(row['passed'] and all(row['checks'].values()) for row in ordinary['cases'])
               and ordinary['frames_saved'] == phase['frames_saved'] == 0
               and phase['passed'] and phase['compared_samples'] == 48
               and onset not in measured and early['onset_label'] == onset
               and early['onset_phase'] == early['first_rise_phase']
               and early['passed'] and all(early['checks'].values())
               and sorted(measured | {onset}) == expected == evidence['covered_crouches'],
               'Every independent crouch requires its matching native measurement')
    wire, shift = retained['original_wire'], retained['shifted_wire']
    io.require(wire['build'] == build['baseline'] and wire['scope'] == evidence['scope']
               and wire['target_writes'] == 126 and shift['result'] == build['variant']
               and shift['verified_root_writes'] == 9,
               'Reviewed ordinary and advanced root publications required')
    for captured in (*ordinary['after'], phase['runs']['early']):
        observed, _ = paired_run(Path(captured['path']), build['output'], 1)
        io.require(observed == captured, 'Native crouch output evidence changed')
    return dict(crouches=expected, measured_crouches=len(expected), source_anchored_crouch=onset)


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
    io.require(build['original'] == source and build['writer']['sha256'] == WRITER_SHA
               and client['sha256'] == CLIENT_SHA,
               'Airborne root and attachment repair requires the measured source and installed build')
    parent, measured = build['input'], build['output']
    io.require(same_bytes(receiver, parent) and all(pin_demo(ref['path']) == ref for ref in (parent, measured)),
               'Receiver must match the complete native-tested input bytes')
    if build['schema'] == COHORT_SCHEMA:
        observation = checked_cohort(build_ref, build, native_ref, evidence)
        labels = build['edited_labels']
        io.require(len(labels) == 98 and sorted(set(labels)) == labels,
                   'Reviewed independent ordinary packet labels required')
    else:
        observation = checked_pair(build_ref, build, native_ref, evidence)
        labels = range(build['first'], build['last']+1)
    targets = {(7, tick) for tick in labels}

    args.out.mkdir()
    log = args.out/'airborne-root-writer.log'
    output = apply_stage(build, receiver, args.out/'candidate.dem', ['apply'], log)
    count = verify_frames(parent['path'], measured['path'], receiver['path'], targets, output['path'])
    events = event_rows(args.source)
    io.require(count == build['frame_count'] and len(events) == build['events_preserved']
               and event_rows(args.receiver) == event_rows(Path(output['path'])) == events
               and all(pin_demo(ref['path']) == ref for ref in (source, receiver, parent, measured))
               and all(io.pin(ref['path']) == ref for ref in (client, build_ref, native_ref)),
               'Airborne repair must preserve the source and all game events')
    print(dump(args.out/'receipt.json', dict(schema='verified-airborne-root-attachment-reapplication.v1',
        producer=io.pin(__file__), source=source, input=receiver, output=output, build=build_ref, native=native_ref,
        client=client, writer_log=io.pin(log), changed_frames=sorted(targets), frame_count=count,
        events_preserved=len(events), measured_window=observation, promoted=False)))
    return 0
