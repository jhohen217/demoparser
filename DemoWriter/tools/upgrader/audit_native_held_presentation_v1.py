"""Audit source weapon identity and native presentation at stable held labels."""

import argparse
from pathlib import Path

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939 import capture_source_weapon_probes_2000948_v1 as capture
from .current_capture_2000939.readonly_hud_render_component_2000948_v1 import FLAGS
from .current_capture_2000939.readonly_pose_2000948_v1 import CLIENT_SHA
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import serializer_paths
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index, scalar
from .readonly_pose_metrics_v1 import compact_pose
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups


IDENTITY_FIELDS = {'m_iItemDefinitionIndex', 'm_nSubclassID', 'm_hOwnerEntity'}


def resident_identity(demo, points, tools, out, role):
    classes, _ = class_and_packet_index(demo['path'])
    mappings = {classes[name]: serializer_paths(tools['schema-reader']['path'], demo['path'], name,
                                                sorted(IDENTITY_FIELDS))
                for name in sorted({p['weapon_class'] for p in points})}
    io.require(all(paths.keys() == IDENTITY_FIELDS for paths in mappings.values()),
               'All held identity fields must resolve in the demo serializer')
    queries = [dict(tick=p['tick'], entity_id=p['handle'] & 0x3fff, serial=p['handle'] >> 14,
                    class_id=classes[p['weapon_class']], field_paths=list(mappings[classes[p['weapon_class']]].values()))
               for p in points]

    def key(row):
        return (row['tick'], row['entity_id'], row['serial'], row['class_id'])

    identities = {key(request): {} for request in queries}
    fields = {cls: {tuple(path): name for name, path in paths.items()} for cls, paths in mappings.items()}
    query = out/(role+'-identity-query.jsonl')
    try:
        with query.open('x', encoding='utf8') as stream:
            write_query_groups(stream, sorted(queries, key=key))
        for row in run([tools['resident-auditor']['path'], demo['path'], str(query)],
                       out/(role+'-identity-audit.log'), decode=read_json_lines, timeout=180):
            name = fields[row['class_id']][tuple(row['field_path'])]
            identity = identities[key(row)]
            io.require(name not in identity, f'Ambiguous weapon identity field {name}')
            identity[name] = scalar(row['value'])
    finally:
        if query.exists():
            retire(query, out)
    io.require(all(values.keys() == IDENTITY_FIELDS for values in identities.values()),
               'Complete typed held weapon identity required')
    return {tick: values for (tick, _, _, _), values in identities.items()}


def check_sample(point, sample, expected):
    tick = point['tick']
    actor, = sample['actors']
    ident = actor['native_weapon_identity']
    io.require(sample['requested_tick'] == sample['actual_paused_console_label'] == tick and
               sample['requested_observer_mode'] == 2 and sample['console_label_stable'] and
               sample['observer_target_bracketed'] and sample['source_weapon_probe'] == point and
               sample['owner_inventory_two_pass_equal'] and actor['two_pass_equal'] and
               actor['index'] == point['pawn'] and actor['source_wire_handle'] == point['pawn_wire_handle'] and
               actor['active_weapon_wire_handle'] == point['handle'] and ident['two_pass_equal'] and
               ident['weapon_full_handle'] == actor['active_weapon_full_handle'],
               f'Exact native pawn and active weapon required at {tick}')
    io.require(expected['m_hOwnerEntity'] == point['pawn_wire_handle'] and
               expected['m_nSubclassID'] == point['subclass'], f'Source owner or subclass differs at {tick}')
    identity = {name: ident['values'][name] for name in ('m_iItemDefinitionIndex', 'm_nSubclassID')}
    hud = sample['hud_pose_links']
    render = sample['render_probe']
    io.require(hud['two_pass_equal'] and hud['render_components']['two_pass_equal'] and
               render['tick'] == tick and render['frames_saved'] == 0 and
               render['measured_in_memory'] == 3 and render['viewmodel_control_restored'] and
               actor['native_weapon_state']['two_pass_equal'], f'Paired render state required at {tick}')
    pose = compact_pose(actor)
    arms, weapon = (hud['models'].get(role) for role in ('hud_arms', 'hud_weapon'))
    flags = hud['render_components']['roles']
    ready = all(flags.get(role, {}).get('component_present') and
                flags[role]['flags'] == dict.fromkeys(FLAGS, 1) for role in ('hud_arms', 'hud_weapon'))
    named = all(actor[role]['model_binding'] and actor[role]['model_name'].endswith('.vmdl') and
                'error.vmdl' not in actor[role]['model_name'] for role in ('pawn', 'weapon'))
    matching_scenes = hud['links']['hud_weapon']['matching_scene_count']
    return dict(tick=tick, pawn=point['pawn'], weapon_class=point['weapon_class'], expected=expected,
                native_identity=identity, item_and_subclass_match=all(expected[k] == v for k, v in identity.items()),
                pawn_model=pose['pawn_model'], weapon_model=pose['weapon_model'], world_models_named=bool(named),
                world_root_to_weapon_anchor=pose['weapon_root_to_pawn_wpn_distance'],
                world_root_to_weapon_anchor_degrees=pose['weapon_root_to_pawn_wpn_angle_degrees'],
                hud_arms=arms['pose']['model_name'] if arms else None,
                hud_weapon=weapon['pose']['model_name'] if weapon else None,
                hud_weapon_parent=weapon['parent_role'] if weapon else None,
                hud_weapon_model_matches=bool(weapon and weapon['pose']['model_name'] == pose['weapon_model']),
                matching_hud_weapon_scenes=matching_scenes, unique_matching_hud_weapon_scene=matching_scenes == 1,
                hud_weapon_bound_to_owner_tree=bool(weapon and weapon['parent_role'] in ('hud_arms', 'held_weapon')),
                hud_components_ready=ready, hud_cache_distance=hud['hud_weapon_to_arm_wpn'],
                render_components=flags, toggle_changed_pixels=render['toggle_changed_gt8'],
                repeat_noise_pixels=render['repeat_changed_gt8'], viewmodel_layer_visible=render['toggle_changed_gt8'] > 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'native', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    plan_ref, plan = document(args.plan)
    native_ref, native = document(args.native)
    source, candidate = plan['source'], plan['candidate']
    client = io.pin(io.GAME/'csgo/bin/win64/client.dll')
    points = plan['points']
    ticks = [point['tick'] for point in points]
    groups = {(point['weapon_class'], point['subclass']) for point in points}
    pawns = {point['pawn'] for point in points}
    capture_ref = io.pin(capture.__file__)
    settled_capture = dict(capture_ref, bytes=6224,
                           sha256='7AF8D19DDF55595EDE589008DAC4750F2F29ED6A5355A3F8222EF115315604ED')
    io.require(plan['schema'] == 'source-derived-native-weapon-probe-windows.v1' and
               not plan['unplanned_groups'] and len(ticks) == len(set(ticks)) and ticks and
               len(groups) == plan['source_class_subclass_groups'] == plan['covered_groups'] and
               pawns == {player['pawn'] for player in plan['roster']} and
               any(ref in native['adapter_sources'] for ref in (capture_ref, settled_capture)) and
               native['demo'] == candidate and native['weapon_probe_plan'] == plan_ref and
               native['requested_probe_ticks'] == ticks and native['scheduled_weapon_probes'] == points and
               native['state'] == 'observations_collected' and not native['failures'] and
               native['modules']['client.dll']['sha256'] == client['sha256'] == CLIENT_SHA and
               native['demo_prediction_control']['actual'] == 1 and native['fps_limit'] == 60 and
               native['frames_saved'] == native['process_memory_writes'] == native['engine_function_calls'] ==
               native['process_exit_code'] == 0 and not native['dll_injection'] and
               all(native[field] for field in ('original_source_unchanged', 'source_plan_unchanged', 'alias_removed',
                                               'owned_process_closed', 'demo_prediction_control_restored',
                                               'fps_limit_controls_restored', 'source_unchanged', 'runtime_unchanged')),
               'Complete owned current-client presentation run required')
    args.out.mkdir()
    from .upgrade_weapon_timing_v1 import TIMING_TOOLS, TOOL_ROOT, reviewed_resident_auditor
    name, digest = TIMING_TOOLS['schema-reader']
    schema_reader = io.pin(TOOL_ROOT/name)
    io.require(schema_reader['sha256'] == digest, 'Exact reviewed identity serializer reader required')
    tools = {'schema-reader': schema_reader, 'resident-auditor': reviewed_resident_auditor()}
    before = resident_identity(source, points, tools, args.out, 'source')
    after = resident_identity(candidate, points, tools, args.out, 'candidate')
    io.require(before == after, 'The converted stream changed a sampled held item or owner')
    rows = [check_sample(point, sample, before[point['tick']])
            for point, sample in zip(points, native['samples'], strict=True)]
    io.require(all(pin_demo(ref['path']) == ref for ref in (source, candidate)) and
               all(io.pin(ref['path']) == ref for ref in (plan_ref, native_ref, client, *tools.values())),
               'Presentation input or evidence changed')
    checks = ('item_and_subclass_match', 'world_models_named', 'hud_weapon_model_matches',
              'unique_matching_hud_weapon_scene', 'hud_weapon_bound_to_owner_tree',
              'hud_components_ready', 'viewmodel_layer_visible')
    failures = {name: [row['tick'] for row in rows if not row[name]] for name in checks}
    passed = not any(failures.values())
    report = dump(args.out/'result.json', dict(schema='source-held-native-presentation-audit.v1',
        producer=io.pin(__file__), plan=plan_ref, native=native_ref, source=source, candidate=candidate,
        client=client, identity_tools=tools, sampled_pawns=sorted(pawns), sampled_weapon_groups=len(groups), sampled_labels=ticks,
        sample_failures=failures, samples=rows, sample_checks_passed=passed))
    print(report, failures)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
