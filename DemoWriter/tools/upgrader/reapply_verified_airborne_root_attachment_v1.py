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
from .initialize_airborne_root_history_v1 import add_zero_publications, field_cell, interrupted_release_writes
from .numeric_report_io_v1 import document
from .reapply_r22_awp_crouch_fade_v1 import apply_stage, same_bytes
from .reapply_verified_body_phase_v1 import verify_frames
from .score_r22_network_contact_v1 import label_rows, paired_run


REVIEWED_CASES = {
    'FDC5BB0354782DDE992E18D28316D885430680AB1722C3411865EB4FC90F8D4C':
        '8B4C68668DB1D10A8934EDC015FC820B9D341C275AF50462850295FD16841CA2',
    '03BFC699743926A7E5066D2150CD0D5DAF185FDE99D219AA8097B0CA09EF4F2D':
        '0CD4CA7A2E61FA1F62B237C7142626A842F500E8007CE04D3E8A2DB55D7FAC2F',
    '5CEAA8A7004C36243C367D72F371C4A445806EE763F79C3C7563E92CACBC7DC6':
        '709A54F63135CE31E780BE28A22CF064D8DA7F73C6A38DF548A865D6E84DBB6E',
    '0964118077C88BD182430B2F86D051565FBE11A16AC6E71711968D31C94E5FB4':
        '712E08C189D492C240B32EB16D5FD2182F81B275120420A399A9CE8C88FACFA1',
}
COHORT_SCHEMA = 'reviewed-independent-airborne-crouch-build.v1'
INITIALIZED_COHORT_SCHEMA = 'reviewed-independent-initialized-crouch-build.v1'
INTERRUPTED_RELEASE_SCHEMA = 'reviewed-independent-interrupted-release-build.v1'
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


def retained_document(reference):
    ref, value = document(reference['path'])
    io.require(ref == reference, 'A reviewed airborne crouch report changed')
    return value


def checked_initialized_cohort(build_ref, build, evidence_ref, evidence):
    """Bind the original repair and the measured zero-initialization extension."""
    io.require(REVIEWED_CASES.get(build_ref['sha256']) == evidence_ref['sha256']
               and evidence['schema'] == 'reviewed-independent-initialized-crouch-evidence.v1'
               and evidence['build'] == build_ref and evidence['frames_saved'] == 0
               and evidence['promoted'] is False, 'Reviewed initialized crouch evidence required')
    earlier_ref = build['earlier']
    earlier = retained_document(earlier_ref)
    earlier_native_ref = evidence['earlier_native']
    old = checked_cohort(earlier_ref, earlier, earlier_native_ref, retained_document(earlier_native_ref))
    extension = retained_document(build['extension'])
    combined = retained_document(build['composition'])
    io.require(earlier['input'] == build['input'] and earlier['output'] == extension['input']
               and extension['output'] == build['output'] and earlier['original'] == extension['original'] == build['original']
               and combined['earlier'] == earlier_ref and combined['extension'] == build['extension']
               and combined['schedule'] == build['schedule'] and combined['ordinary_labels'] == build['edited_labels']
               and combined['writer'] == build['writer'] and combined['events_preserved'] == build['events_preserved']
               and combined['retained'] == build['output'] and combined['writes'] == 610 and combined['identical'],
               'Initialized crouch schedules must reproduce the exact measured output')
    scope = retained_document(evidence['scope'])
    residency = retained_document(evidence['resident_readback'])
    envelope = retained_document(evidence['packet_envelope'])
    reproduction = retained_document(evidence['schedule_reproduction'])
    repeat_audit = retained_document(evidence['repeat_audit'])
    io.require(residency['trial'] == build['extension'] and residency['scope'] == evidence['scope']
               and residency['exact_changed_cells'] == 484 and residency['explicit_zero_initializations'] == 88
               and envelope['trial'] == build['extension'] and envelope['frames'] == build['frame_count']
               and envelope['changed_ordinary_packets'] == 352
               and reproduction['trial'] == extension['plan'] and reproduction['total_writes'] == 484
               and reproduction['identical'] and repeat_audit['primary'] == evidence['primary']
               and repeat_audit['repeat'] == evidence['repeat'],
               'Resident neutral publications and their restores must be verified')
    draft = retained_document(reproduction['draft'])
    prior_writes = retained_document(earlier['schedule'])['writes']
    draft_writes = retained_document(draft['schedule'])['writes']
    initialized = add_zero_publications(draft_writes, draft['cases'], prior_writes)
    merged = sorted((*prior_writes, *initialized), key=field_cell)
    io.require(draft['input'] == extension['input'] and draft['prior'] == earlier_ref
               and retained_document(reproduction['reproduced_schedule'])['writes'] == initialized
               and retained_document(build['schedule'])['writes'] == merged,
               'Source-timed publications do not reproduce the reviewed schedule')
    expected = {row['crouch'] for row in scope['cases']}
    remaining = expected.copy()
    for key in ('primary', 'repeat', 'isolated'):
        metrics = retained_document(evidence[key])
        io.require(metrics['trial'] == build['extension'] and metrics['scope'] == evidence['scope']
                   and metrics['frames_saved'] == 0 and metrics['promoted'] is False,
                   'Initialized crouch observation is bound to a different input')
        cases = metrics['cases']
        io.require({row['crouch'] for row in cases} == remaining and len(cases) == len(remaining),
                   'Repeat evidence must cover exactly the previously unresolved crouches')
        passed = {row['crouch'] for row in cases if row['passed'] and all(row['checks'].values())}
        io.require(metrics['total'] == len(cases) and metrics['passed'] == len(passed),
                   'Native crouch comparison counts differ')
        remaining -= passed
        for role, demo in (('before', extension['input']), ('after', extension['output'])):
            capture = metrics['runs'][role]
            observed, _ = paired_run(Path(capture['path']), demo, 1)
            io.require(observed == capture, 'Initialized crouch capture bytes changed')
    playback = evidence['playback']
    io.require(len(expected) == 44 and not remaining and not expected.intersection(old['crouches'])
               and playback['demo_sha256'] == build['output']['sha256'] and len(playback['seek_labels']) == 160,
               'All initialized crouches and exact playback checks must be verified')
    return dict(crouches=sorted(expected.union(old['crouches'])), measured_crouches=58,
                initialized_crouches=len(expected), source_anchored_crouch=old['source_anchored_crouch'])


def checked_interrupted_release(build_ref, build, evidence_ref, evidence):
    """Rebuild the signed release curve and bind it to the isolated native run."""
    io.require(REVIEWED_CASES.get(build_ref['sha256']) == evidence_ref['sha256']
               and evidence['schema'] == 'reviewed-independent-interrupted-release-evidence.v1'
               and evidence['build'] == build_ref and evidence['frames_saved'] == 0
               and evidence['promoted'] is False, 'Reviewed interrupted release evidence required')
    prior_ref, prior_native = build['previous'], evidence['previous_native']
    prior = retained_document(prior_ref)
    previous = retained_document(prior_native)
    ancestry = checked_initialized_cohort(prior_ref, prior, prior_native, previous)
    trial = retained_document(build['extension'])
    composition = retained_document(build['composition'])
    io.require(prior['output'] == trial['input'] and trial['output'] == build['output']
               and prior['input'] == build['input'] and prior['original'] == trial['original'] == build['original']
               and prior['writer'] == build['writer'] == composition['writer']
               and composition['previous'] == prior_ref and composition['previous_native'] == prior_native
               and composition['extension'] == build['extension'] and composition['retained'] == build['output']
               and composition['frame_count'] == build['frame_count'] == prior['frame_count']
               and composition['events_preserved'] == build['events_preserved'] == prior['events_preserved']
               and composition['identical'] and composition['schedule'] == build['schedule'],
               'The signed release must compose with the preceding measured output')

    rule = retained_document(build['source_rule'])
    plan = retained_document(trial['plan'])
    clock = retained_document(rule['clock'])
    io.require(rule['plan'] == trial['plan'] and rule['clock'] == plan['clock']
               and rule['protected'] == prior['schedule'] and rule['expected'] == plan['schedule']
               and clock['build'] == prior['extension'] and plan['input'] == trial['input'],
               'The release clock must bind the same source and previously checked packet fields')
    case, = plan['cases']
    crouch = case['crouch']
    row, = (row for row in clock['cases'] if row['crouch'] == crouch)
    protected = retained_document(prior['schedule'])['writes']
    writes = interrupted_release_writes(row, rule['pawn_field'], rule['held_field'], protected)
    merged = sorted((*protected, *writes), key=field_cell)
    edited = sorted({write['tick'] for write in merged})
    io.require(writes == retained_document(plan['schedule'])['writes']
               and len(writes) == rule['writes'] == trial['total_writes']
               and retained_document(build['schedule'])['writes'] == merged
               and build['edited_labels'] == composition['edited_labels'] == edited,
               'The signed source curve must reproduce all verified packet writes')

    comparison = retained_document(evidence['comparison'])
    scope = retained_document(comparison['scope'])
    observed, = comparison['cases']
    run_case, = scope['cases']
    io.require(comparison['trial'] == build['extension'] == scope['trial']
               and composition['comparison'] == evidence['comparison']
               and comparison['passed'] == comparison['total'] == 1 and observed['passed']
               and comparison['frames_saved'] == 0 and comparison['promoted'] is False
               and observed['crouch'] == run_case['crouch'] == crouch
               and observed['checks'].get('release_subframe') is True and all(observed['checks'].values())
               and crouch not in ancestry['crouches'], 'Isolated airborne release gate required')
    for role, demo in (('before', trial['input']), ('after', trial['output'])):
        capture = comparison['runs'][role]
        capture_ref, report = paired_run(Path(capture['path']), demo, 1)
        io.require(capture_ref == capture and report['requested_probe_ticks'] == [run_case['start']],
                   'The interrupted release capture differs from the measured source window')

    playback = evidence['playback']
    earlier_labels = previous['playback']['seek_labels']
    labels = playback['seek_labels']
    io.require(playback['demo_sha256'] == build['output']['sha256'] and playback['opening_tick'] == 0
               and labels[:len(earlier_labels)] == earlier_labels
               and set(trial['ordinary_packets']) <= set(labels[len(earlier_labels):]),
               'All preceding seek labels and release edits must be checked on the exact successor bytes')
    crouches = sorted((*ancestry['crouches'], crouch))
    return dict(ancestry, crouches=crouches, measured_crouches=len(crouches), interrupted_release=crouch)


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
    if build['schema'] == INTERRUPTED_RELEASE_SCHEMA:
        observation = checked_interrupted_release(build_ref, build, native_ref, evidence)
        labels = build['edited_labels']
    elif build['schema'] == INITIALIZED_COHORT_SCHEMA:
        observation = checked_initialized_cohort(build_ref, build, native_ref, evidence)
        labels = build['edited_labels']
        io.require(sorted(set(labels)) == labels, 'Reviewed initialized ordinary packet labels required')
    elif build['schema'] == COHORT_SCHEMA:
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
