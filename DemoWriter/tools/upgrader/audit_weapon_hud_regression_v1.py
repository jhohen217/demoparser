"""Gate native first-person weapon meshes on an exact demo and a fixed sample plan."""

import argparse
from pathlib import Path

from ..source2_resource_id import resource_id
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import GAME, SCRATCH, ordinary_path, pin, require
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document


R19_PROFILE = (Path(__file__).resolve().parents[2] / 'reports' /
               'current-native-pose-2000946-20261118' / 'r19-first-person-regression-plan.json')
R19_REQUIRED_SEEKS = (1, 1453, 1703, 2014, 2126, 2432, 2623, 3215, 3379, 3839, 3841, 5125, 7800, 1453, 1)


def check_r19_seek_coverage(playback):
    observed = iter(playback['seek_labels'])
    require(playback['opening_tick'] == 1 and all(label in observed for label in R19_REQUIRED_SEEKS),
            'r19 regression requires the original opening, weapon and checkpoint seeks, including backward seeks')


def score(case, row, *, require_hud_skeleton=False):
    hud = row.get('hud') or {}
    weapon = hud.get('selected_weapon') or {}
    ready = [value for value in hud.get('weapons', ()) if value['ready']]
    pixels = row['render_probe']
    observer = row.get('followed', {}).get('witness', {})
    minimum_pixels = case.get('min_toggle_pixels', 1)
    checks = dict(
        exact_label=row['barrier']['stable_paused_label'] and row['barrier']['destination'] == case['label'],
        followed_pawn=observer.get('mode') == 2 and observer.get('target_wire_handle') == case['pawn_wire']
        and hud.get('pawn_wire') == case['pawn_wire'],
        held_generation=hud.get('active_weapon') == case['weapon_wire'] and row['item'] == case['item'],
        subclass='subclass' not in case or row.get('weapon_fields', {}).get('m_nSubclassID') == case['subclass'],
        correct_weapon=bool((hud.get('arms') or {}).get('ready')) and ready == [weapon]
        and weapon.get('model') == hud.get('world_weapon') == case['model']
        and weapon.get('parent_role') in ('hud_arms', 'held_weapon'),
        mesh_mask=type(weapon.get('mesh_mask')) is int and weapon['mesh_mask'] == case['mesh_mask'],
        visible_response=pixels['tick'] == case['label'] and pixels['frames_saved'] == 0
        and pixels['measured_in_memory'] == 3 and pixels['viewmodel_control_restored']
        and pixels['toggle_changed_gt8'] > pixels['repeat_changed_gt8'] >= 0
        and pixels['toggle_changed_gt8'] >= minimum_pixels,
    )
    if require_hud_skeleton:
        masters = (weapon.get('animation_binding') or {}).get('master_count')
        checks['hud_skeleton_binding'] = type(masters) is int and masters == 1
    return dict(label=case['label'], item=case['item'], expected_mask=case['mesh_mask'],
                observed_mask=weapon.get('mesh_mask'), pixels=pixels['toggle_changed_gt8'],
                repeat_pixels=pixels['repeat_changed_gt8'], min_toggle_pixels=minimum_pixels,
                checks=checks, passed=all(checks.values()))


def inventory_coverage(cases, mesh):
    choices = mesh['choices']
    require(mesh['schema'] == 'weapon-bodygroups-upgrade.v1' and mesh['discovery'] is True
            and not mesh['unmatched'] and not mesh['excluded_creates']
            and len(choices) == mesh['physical_creates_checked'] > 0
            and all(row['value'] for row in choices), 'Complete weapon creation inventory required')
    assets = {tuple(row['asset'][:3]) for row in choices}
    observed = {(case['item'], resource_id(case['model'])) for case in cases}
    missing = sorted(asset for asset in assets if asset[1:] not in observed)
    require(not missing, f'First-person plan omits inventory class, item and model combinations: {missing}')
    return dict(weapon_classes=len({asset[0] for asset in assets}), item_models=len(assets),
                physical_creates=len(choices))


def presentation_inventory(receipt_path, demo, cases):
    receipt_ref, receipt = document(receipt_path)
    require(receipt['schema'] == 'weapon-presentation-upgrade.v1'
            and receipt['output']['sha256'] == demo['sha256']
            and receipt['output']['bytes'] == demo['bytes']
            and receipt['native_weapon_hud_qualified'] is True,
            'Presentation receipt must describe the exact final demo')
    mesh_ref, mesh = document(receipt['weapon_bodygroups']['path'])
    require(mesh_ref == receipt['weapon_bodygroups'] and mesh['source'] == receipt['source']
            and mesh['physical_creates_checked'] == receipt['physical_creates_checked']
            and mesh['events_preserved'] == receipt['events_preserved'] > 0,
            'Presentation receipt has a mismatched weapon creation inventory')
    return dict(**inventory_coverage(cases, mesh), presentation=receipt_ref, weapon_bodygroups=mesh_ref)


def audit(demo_path, native_path, plan_path, *, presentation_receipt=None, require_hud_skeleton=False):
    demo = pin_demo(demo_path)
    native, report = document(native_path)
    plan_ref, plan = document(plan_path)
    client = pin(GAME / 'csgo/bin/win64/client.dll')
    require(report['state'] == 'observations_collected' and not report['failures']
            and report['owned_process_closed'] and report['process_exit_code'] == 0
            and report['source_unchanged'] and report['runtime_unchanged'] and report['alias_removed']
            and report['adapter_sources_unchanged'] and report['demo_prediction_control_restored']
            and report['frames_saved'] == report['process_memory_writes'] == report['engine_function_calls'] == 0
            and not report['dll_injection'] and report['demo']['sha256'] == demo['sha256']
            and report['modules']['client.dll']['sha256'] == client['sha256'],
            'Frame-free native evidence must bind this demo and the installed client')
    require(plan['schema'] == 'native-weapon-hud-regression-plan.v1', 'Weapon mesh sample plan required')
    cases = plan['cases']
    require(0 < len(cases) <= 128 and all(
        type(case['mesh_mask']) is int and 0 < case['mesh_mask'] < 1 << 64
        and type(case.get('min_toggle_pixels', 1)) is int and case.get('min_toggle_pixels', 1) > 0
        and ('subclass' not in case or (type(case['subclass']) is int and 0 < case['subclass'] < 1 << 32))
        for case in cases), 'Invalid mesh mask, subclass or visibility threshold in sample plan')
    inventory = None if presentation_receipt is None else presentation_inventory(presentation_receipt, demo, cases)
    opening = report['continuous_opening']
    require(opening['drawhud_restored'], 'HUD overlay settings did not restore')
    samples = {row['label']: row for row in opening['rows']}
    required = {case['label'] for case in cases}
    require(len(samples) == len(opening['rows']) and len(required) == len(cases) and samples.keys() == required,
            'Native evidence must cover every planned label exactly once')
    rows = [score(case, samples[case['label']], require_hud_skeleton=require_hud_skeleton) for case in cases]
    require(pin_demo(demo_path) == demo and pin(native['path']) == native and pin(plan_ref['path']) == plan_ref
            and pin(client['path']) == client, 'Regression input changed during validation')
    result = dict(schema='native-weapon-hud-regression.v1', producer=pin(__file__), demo=demo, native=native,
                  plan=plan_ref, client=client, passed=all(row['passed'] for row in rows), rows=rows)
    if inventory is not None:
        require(all(pin(ref['path']) == ref for ref in (inventory['presentation'], inventory['weapon_bodygroups'])),
                'Presentation inventory changed during validation')
        result['inventory'] = inventory
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path)
    for name in ('native', 'out'):
        parser.add_argument(f'--{name}', required=True, type=Path)
    profile = parser.add_mutually_exclusive_group(required=True)
    profile.add_argument('--plan', type=Path, help='Read a custom diagnostic sample plan')
    profile.add_argument('--r19-profile', action='store_true',
                         help='Require all reviewed r19 holds and HUD skeleton bindings, EOF and ordered seeks')
    parser.add_argument('--presentation-receipt', type=Path,
                        help='Require a rendered hold for every item/model in the final presentation inventory')
    parser.add_argument('--playback-report', type=Path, help='Require EOF and exact native seeks for the same demo')
    parser.add_argument('--seek-plan', type=Path, help='Expected opening and seek labels for the playback report')
    args = parser.parse_args(argv)
    if (args.playback_report is None) != (args.seek_plan is None):
        parser.error('--playback-report and --seek-plan must be used together')
    if args.r19_profile and args.playback_report is None:
        parser.error('--r19-profile requires --playback-report and --seek-plan')
    try:
        ordinary_path(args.out.parent, (SCRATCH,))
        plan_path = R19_PROFILE if args.r19_profile else args.plan
        result = audit(args.demo, args.native, plan_path, presentation_receipt=args.presentation_receipt,
                       require_hud_skeleton=args.r19_profile)
        if args.playback_report is not None:
            from .check_native_playback_receipt_v1 import checked_playback

            result['native_playback'] = checked_playback(result['demo'], args.playback_report, args.seek_plan)
        if args.r19_profile:
            check_r19_seek_coverage(result['native_playback'])
        print(dump(args.out, result))
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f'First-person mesh regression gate failed: {error}\n')
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
