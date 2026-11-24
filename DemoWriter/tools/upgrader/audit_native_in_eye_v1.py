"""Score exact-label native HUD attachment and in-memory visibility observations."""

import argparse
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, ordinary_path, pin, require
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document


def presentation(label, identity, pixels):
    hud = identity.get('hud', {})
    arms = hud.get('arms') or {}
    selected = hud.get('selected_weapon') or {}
    ready_weapons = [w for w in hud.get('weapons', []) if w['ready']]
    checks = dict(
        stable_hud=bool(identity.get('two_pass_equal')),
        visible_arms=bool(arms.get('ready')),
        one_ready_hud_weapon=len(ready_weapons) == 1 and ready_weapons[0] == selected,
        held_model_matches=bool(selected) and selected.get('model') == hud['world_weapon'],
        attached_to_owner_tree=selected.get('parent_role') in ('hud_arms', 'held_weapon'),
        viewmodel_changes_pixels=(pixels['tick'] == label and pixels['frames_saved'] == 0
            and pixels['measured_in_memory'] == 3 and pixels['viewmodel_control_restored']
            and pixels['toggle_changed_gt8'] > pixels['repeat_changed_gt8'] >= 0),
    )
    return dict(label=label, identity=identity.get('values'), read_error=identity.get('error'),
                world_weapon=hud.get('world_weapon'), arms_model=arms.get('model'),
                hud_weapon=selected.get('model'), ready_weapon_models=[w['model'] for w in ready_weapons],
                toggle_changed_pixels=pixels['toggle_changed_gt8'], repeat_noise_pixels=pixels['repeat_changed_gt8'],
                pixel_bounds=pixels['bounds'],
                checks=checks, passed=all(checks.values()))


def native_rows(report):
    if 'continuous_opening' in report:
        rows = report['continuous_opening']['rows']
        for row in rows:
            label = row['label']
            require(row['barrier']['destination'] == label and row['barrier']['stable_paused_label']
                    and row['camera']['mode'] == 2, 'Expected exact in-eye draw label')
            ident = row['attachment']
            require('error' in ident or ident['values']['m_iItemDefinitionIndex'] == row['item'],
                    'Native draw item differs from expected source switch')
            yield presentation(label, ident, row['render_probe'])
    else:
        for row in report['samples']:
            actor, = row['actors']
            require(row['requested_tick'] == row['actual_paused_console_label'] and row['console_label_stable']
                    and row['requested_observer_mode'] == 2 and row['observer_target_bracketed'],
                    'Expected exact followed in-eye label')
            yield presentation(row['requested_tick'], actor['native_weapon_identity'], row['render_probe'])


def audit(path, client_sha):
    ref, report = document(path)
    require(report['state'] == 'observations_collected' and not report['failures'] and report['owned_process_closed']
            and report['process_exit_code'] == 0 and report['alias_removed'] and report['source_unchanged']
            and report['runtime_unchanged'] and report['adapter_sources_unchanged']
            and report['demo_prediction_control']['actual'] == 1 and report['demo_prediction_control_restored']
            and report['modules']['client.dll']['sha256'] == client_sha
            and report['frames_saved'] == report['engine_function_calls'] == report['process_memory_writes'] == 0
            and not report['dll_injection'] and report['demo'] == pin_demo(report['demo']['path']),
            'Exact native in-eye readback and owned closure required')
    rows = list(native_rows(report))
    require(rows and len({row['label'] for row in rows}) == len(rows), 'Unique in-eye labels required')
    return dict(schema='native-in-eye-hud-observation.v1', report=ref, producer=pin(__file__), demo=report['demo'],
                client=report['modules']['client.dll'], rows=rows, passed=sum(row['passed'] for row in rows),
                failures=[row['label'] for row in rows if not row['passed']], frames_saved=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--native', type=Path, required=True)
    parser.add_argument('--client-sha256', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    ordinary_path(args.out.parent, (SCRATCH,))
    score = audit(args.native, args.client_sha256.upper())
    print(dump(args.out, score))


if __name__ == '__main__':
    main()
