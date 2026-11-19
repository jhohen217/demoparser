"""Check resident low2 recipe identity and bind Aim to converted wire angles."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .aim_weapon_context_2000947_v1 import AimWeaponContexts
from .body_aim_event_inputs_v1 import AimEventInputs
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .qualify_opening_body_history_v1 import metadata
from .source_aim_values_v1 import source_angles
from .source_body_aim_values_v1 import SourceBodyAimValues
from .source_body_history_admission_v1 import HistoryAdmission
from .source_body_history_admission_v2 import HistoryAdmission as ForcedGripAdmission
from .source_state_deltas_v1 import expand, verify
from .task_resource_index_map_v2 import ResourceIndexMap


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('rebuild', 'demo', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--actions', type=Path)
    parser.add_argument('--history-plan', type=Path)
    parser.add_argument('--cache-audit', type=Path)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    rebuild_ref, rebuilt = document(args.rebuild)
    encoded_ref, encoded = document(Path(rebuilt['encoded_input']['path']))
    io.require(encoded_ref == rebuilt['encoded_input'] and rebuilt['all_living_recipes_roundtrip'],
               'Checked rebuilt body input required')
    original_ref, original = document(Path(encoded['original_catalog']['path']))
    io.require(original_ref == encoded['original_catalog'], 'Original body inputs changed')
    originals = {entry['actor']['pawn_wire']: entry['catalog'] for entry in original['actors']}
    demo = pin_demo(args.demo)
    clocks = [(row['label'], row['server_tick']) for row in encoded['clock']]
    dict_clock = dict(clocks)
    mapping = ResourceIndexMap.current()
    context = dict(mapping.context(2), recipe_version=2)
    io.require(context == rebuilt['context'] and mapping.reference == rebuilt['resource_map'],
               'Exact rebuilt resource context required')
    verified = {row['actor']['pawn_wire']: row for row in rebuilt['actors']}
    io.require(bool(args.actions) == bool(args.history_plan), 'Provide both action trace and history metadata')
    actions_by_wire = {}
    dependencies = []
    if args.cache_audit:
        cache_ref, cache = document(args.cache_audit)
        phase_ref, phase = document(Path(cache['phase_audit']['path']))
        io.require(bool(args.actions) and phase_ref == cache['phase_audit'] and phase['demo'] == demo
                   and cache['client'] == AimWeaponContexts.current().client
                   and cache['weight255_maps_to_one']
                   and cache['cached_pose_read_bypassed_at_weight_one_or_hand_flag'],
                   'Bound Aim cache proof and source action history required')
        dependencies.extend([cache_ref, phase_ref, cache['client']])
    if args.actions:
        action_ref, action_catalog = document(args.actions)
        history_ref, history_plan = document(args.history_plan)
        io.require(action_catalog['source'] == encoded['original_source'], 'Action trace source mismatched')
        base, qualification, clips, rules, dependencies = metadata(history_plan)
        dependencies.extend([action_ref, history_ref])
        actions_by_wire = {entry['actor']['pawn_wire']: entry['body_action_intents'] for entry in action_catalog['actors']}
        contexts = AimWeaponContexts.current()
        event_inputs = AimEventInputs(clips, rules)
        settings = qualification['settings']
        interval = base['interval']
    tools = Toolset()
    args.out.mkdir()
    raw = args.out / 'temporary-pose.csv'
    actors = []
    for entry in encoded['actors']:
        ref, actor = document(Path(entry['catalog']['path']))
        io.require(ref == entry['catalog'], 'Converted wire-angle catalog changed')
        verify(actor['records'], clocks, actor['source_digest'], actor['samples'])
        angles = {label: row for label, _, row in expand(actor['records'], clocks)}
        pawn = entry['actor']['pawn']
        original_actor_ref = originals[entry['actor']['pawn_wire']]
        actual_ref, original_actor = document(Path(original_actor_ref['path']))
        io.require(actual_ref == original_actor_ref and original_actor['actor'] == entry['actor'],
                   'Exact original pawn required for the eye-angle comparison')
        verify(original_actor['records'], clocks, original_actor['source_digest'], original_actor['samples'])
        eyes = {label: row['m_angEyeAngles'] for label, _, row in expand(original_actor['records'], clocks)}
        subprocess.run([str(tools.tool('demo-writer')), 'pose', str(args.demo), '--entity', str(pawn),
                        '--from', '1', '--to', str(clocks[-1][0]), '--output', str(raw)],
                       check=True, capture_output=True, timeout=180)
        digest = hashlib.sha256()
        counts = Counter()
        history_counts = Counter()
        scalar_disagreements = {name: Counter() for name in
                                ('member80.raw8', 'member84.raw8', 'member97.raw3', 'member98.raw5')}
        history_runs = []
        model = certificate = forced_grip = None
        entry_ranges = []
        entry_range = None
        action_index = 0
        last_tick = last_header = None
        angles_by_publication = Counter()
        if actions_by_wire:
            action_ref = actions_by_wire[entry['actor']['pawn_wire']]
            actual_ref, actions = document(Path(action_ref['path']))
            io.require(actual_ref == action_ref and actions['actor'] == entry['actor'], 'Action generation changed')
            dependencies.append(actual_ref)
        largest = {'yaw_raw16': 0, 'pitch_raw16': 0}
        with raw.open(newline='') as stream:
            for row in csv.DictReader(stream):
                if row['life_state'] != '0':
                    model = certificate = forced_grip = entry_range = None
                    continue
                tick = int(row['tick'])
                topology = bytes.fromhex(row['topology_hex'])
                payload = bytes(int(row['b' + str(i)]) for i in range(int(row['payload_len'])))
                decoded = decode(topology, payload, context)
                io.require(encode_fields(decoded['topology']) == topology
                           and encode_fields(decoded['payload']) == payload, 'Complete recipe round trip required')
                digest.update(struct.pack('<iI', tick, len(payload)) + topology + payload)
                counts['living'] += 1
                aims = [task for task in decoded['tasks'] if task['type_id'] == 14]
                fields = {field['name']: field['raw'] for field in decoded['payload']['fields']}
                header = fields['header']
                if actions_by_wire:
                    if last_tick is not None and (tick != last_tick + 1 or header < last_header):
                        model = certificate = forced_grip = entry_range = None
                        history_counts['continuity_resets'] += 1
                    changed_header = header != last_header
                    last_tick, last_header = tick, header
                    changes = actions['changes']
                    while action_index + 1 < len(changes) and changes[action_index + 1]['tick'] <= tick:
                        action_index += 1
                    action = changes[action_index]
                    if len(aims) != 1 or not action['current_phase_available'] or action['tick'] > tick:
                        model = certificate = forced_grip = entry_range = None
                        history_counts['unresolved_action_or_aim'] += 1
                    elif changed_header:
                        if certificate is None:
                            certificate = HistoryAdmission(contexts, interval=interval, settings=settings)
                            if args.cache_audit:
                                forced_grip = ForcedGripAdmission(contexts, interval=interval, settings=settings)
                            model = SourceBodyAimValues(
                                contexts, event_inputs, pawn_wire=entry['actor']['pawn_wire'],
                                interval=interval, settings=settings, initial_context=contexts.cold_context(),
                                initial_hand_enabled=False, initial_action_active=False, initial_recovery_active=False,
                            )
                            history_runs.append(dict(first_publication=tick, admitted_at=None))
                        samples = []
                        for task in decoded['tasks']:
                            if task['type_id'] == 1:
                                sample_prefix = f"task{task['index']}.sample."
                                samples.append((mapping.resource_name(fields[sample_prefix + 'resource_index'], 2),
                                                fields[sample_prefix + 'normalized_time_raw16']))
                        try:
                            values = model.advance(tick, pawn_wire=entry['actor']['pawn_wire'],
                                                   weapon=action['weapon'], kind=action['kind'],
                                                   phase=action['phase'], samples=samples)
                        except ValueError as error:
                            history_counts['refused: ' + str(error)] += 1
                            model = certificate = forced_grip = entry_range = None
                        else:
                            flags = {key: values['event_inputs'][key]
                                     for key in ('hand_enabled', 'action_active', 'action_ending')}
                            certificate.advance(tick, weapon=action['weapon'], **flags)
                            if forced_grip is not None:
                                forced_grip.advance(tick, weapon=action['weapon'], **flags)
                            if certificate.ready and history_runs[-1]['admitted_at'] is None:
                                history_runs[-1].update(admitted_at=tick, certificate=certificate.receipt())
                    if certificate and certificate.ready:
                        history_counts['scalar_history_admitted'] += 1
                    else:
                        history_counts['scalar_history_unresolved'] += 1
                    if args.cache_audit:
                        candidate_fields = model.last['fields'] if model and forced_grip.ready else None
                        if candidate_fields is not None:
                            history_counts['forced_grip_history_admitted'] += 1
                            prefix = f"task{aims[0]['index']}.aim."
                            agrees = True
                            for key, differences in scalar_disagreements.items():
                                existing, predicted = fields[prefix + key], candidate_fields[key]
                                if existing != predicted:
                                    differences[f'{existing}->{predicted}'] += 1
                                    agrees = False
                            if agrees:
                                history_counts['admitted_existing_scalar_prefix_exact'] += 1
                                skips_read = (candidate_fields['member80.raw8'] == 255
                                              or candidate_fields['member94.raw1'] == 1)
                                history_counts['admitted_prefix_exact_skips_cache_pose_read'] += skips_read
                                if entry_range is None and skips_read:
                                    entry_range = dict(first=tick, last=tick, publications=0,
                                                       first_header=header, first_fields=candidate_fields,
                                                       certificate=forced_grip.receipt())
                                    entry_ranges.append(entry_range)
                                if entry_range is not None:
                                    entry_range['last'] = tick
                                    entry_range['publications'] += changed_header
                            else:
                                entry_range = None
                        else:
                            history_counts['forced_grip_history_unresolved'] += 1
                            entry_range = None
                source = angles[tick]
                if len(aims) != 1 or source['effective_aim'] is None:
                    counts['no_single_aim' if len(aims) != 1 else 'unavailable_effective_aim'] += 1
                    continue
                body = source['body_rotation']
                if body[0] != 0 or body[2] != 0:
                    counts['nonupright_body'] += 1
                    continue
                predicted = source_angles(source['effective_aim'], body)
                eye_only = source_angles(eyes[tick], body)
                prefix = f"task{aims[0]['index']}.aim."
                errors = {
                    'yaw_raw16': abs(predicted['member74_raw16'] - fields[prefix + 'member74.raw16']),
                    'pitch_raw16': abs(predicted['member78_raw16'] - fields[prefix + 'member78.raw16']),
                }
                counts['axis_pairs_compared'] += 1
                counts['axis_pairs_within_one_raw_count'] += max(errors.values()) <= 1
                eye_error = max(abs(eye_only[f'member{member}_raw16'] - fields[f'{prefix}member{member}.raw16'])
                                for member in (74, 78))
                counts['raw_eye_pairs_within_one_raw_count'] += eye_error <= 1
                counts['effective_aim_only_matches'] += max(errors.values()) <= 1 < eye_error
                counts['raw_eye_only_matches'] += eye_error <= 1 < max(errors.values())
                angles_by_publication[str(header - dict_clock[tick])] += 1
                for axis, error in errors.items():
                    largest[axis] = max(error, largest[axis])
        expected = verified[entry['actor']['pawn_wire']]
        io.require(digest.hexdigest().upper() == expected['all_recipe_digest']
                   and counts['living'] == expected['counts']['living_roundtrips'],
                   'Timing or presentation stage changed a living body recipe')
        actors.append(dict(actor=entry['actor'], counts=dict(counts), max_axis_difference=largest,
                           living_recipe_digest=digest.hexdigest().upper(),
                           encoded_header_minus_source_tick=dict(angles_by_publication),
                           history_counts=dict(history_counts), history_runs=history_runs,
                           existing_scalar_disagreements={name: dict(counts)
                                                         for name, counts in scalar_disagreements.items()},
                           possible_cold_entry_ranges=entry_ranges))
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == demo, 'Demo changed during recipe verification')
    io.require(all(io.pin(ref['path']) == ref for ref in dependencies), 'History inputs changed')
    receipt = dict(schema='continuous-body-recipe-role-audit.v2', producer=io.pin(__file__), demo=demo,
                   rebuild=rebuild_ref, encoded=encoded_ref, original=original_ref, actors=actors,
                   all_living_recipes_byte_exact=True, temporary_pose_export=io.pin(raw), history_inputs=dependencies,
                   aim_axis_comparison='Compare draft recoil-adjusted Aim and original raw eye angles against the EXE. Both use the same decoded converted wire body angle and publication label.',
                   cache_static_audit=cache_ref if args.cache_audit else None,
                   checkpoint_cache_qualified=False, aim_changes_applied=False, conversion_qualified=False)
    output = args.out / 'result.json'
    with output.open('x', encoding='utf8') as stream:
        json.dump(receipt, stream, indent=2)
    print(json.dumps(dict(receipt=io.pin(output), living=sum(row['counts']['living'] for row in actors),
                          axes_compared=sum(row['counts'].get('axis_pairs_compared', 0) for row in actors),
                          axes_within_one=sum(row['counts'].get('axis_pairs_within_one_raw_count', 0) for row in actors))))


if __name__ == '__main__':
    main()
