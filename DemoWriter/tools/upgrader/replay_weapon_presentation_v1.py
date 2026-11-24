"""Rebuild weapon presentation from a checked movement-render receiver."""

import argparse
import json
from pathlib import Path
import subprocess

from . import audit_weapon_hud_regression_v1 as hud
from . import complete_weapon_presentation_v1 as complete
from . import replay_body_presentation_bridge_v1 as bridge
from . import restore_settled_draw_carry_v1 as draw_carry
from . import restore_weapon_bodygroups_v1 as bodygroups
from . import validate_light_probe_binding_v1 as light_probes
from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .replay_current_body_chain_v1 import read_retained, same_demo


SCHEMA = 'verified-weapon-presentation-chain.v1'
CURRENT_SCHEMA = 'verified-weapon-presentation-chain.v2'
BRIDGE_SCHEMA = 'verified-weapon-presentation-chain.v3'
BUILD_FIELDS = {'render_gate', 'draw_carry', 'bodygroups'}
PLAN_FIELDS = BUILD_FIELDS | {'playback', 'seek_plan', 'native_hud', 'hud_plan'}
HUD_REGRESSION_PROFILES = {
    '102D5A6432ECA49C89185B94768B1A139573D17307D3C433FB5BDFE8AB5C0264':
        Path(__file__).with_name('profiles') / 'first_person_inventory_regression_14055_nuke.json',
}


def checked_hud_scope(source, plan_ref, *, full=False):
    profile_path = HUD_REGRESSION_PROFILES.get(source['sha256'])
    if profile_path is None:
        return None
    if full:
        profile_path = profile_path.with_name('first_person_full_inventory_regression_14055_nuke.json')
    profile_ref, profile = document(profile_path)
    plan = read_retained(plan_ref)
    by_label = {case['label']: case for case in plan['cases']}
    missing = [case['label'] for case in profile['cases'] if by_label.get(case['label']) != case]
    io.require(not missing, f'First-person regression plan omits or changes required samples at {missing}')
    return profile_ref


def checked_inputs(source, plan):
    schema = plan.get('schema')
    fields = {SCHEMA: PLAN_FIELDS, CURRENT_SCHEMA: BUILD_FIELDS | {'current_client'},
              BRIDGE_SCHEMA: BUILD_FIELDS | {'current_client', 'body_bridge'}}
    io.require(schema in fields and plan.keys() == fields[schema] | {'schema'},
               'Verified weapon presentation chain required')
    gate, draw, mesh = (read_retained(plan[name]) for name in ('render_gate', 'draw_carry', 'bodygroups'))
    io.require(gate['schema'] == 'movement-render-gate-upgrade.v1'
               and draw['schema'] == 'settled-draw-carry-upgrade.v1'
               and mesh['schema'] == 'weapon-bodygroups-upgrade.v1'
               and gate['source'] == draw['source'] == mesh['source'] == source
               and gate['output'] == draw['input'] and draw['upstream'] == plan['render_gate']
               and same_demo(draw['output'], mesh['input'])
               and gate['events_preserved'] == draw['events_preserved'] == mesh['events_preserved'] > 0
               and mesh['discovery'] is True and not mesh['unmatched'] and not mesh['excluded_creates'],
               'Render, draw and complete bodygroup receipts must describe the same source and receiver chain')
    io.require(pin_demo(gate['output']['path']) == gate['output']
               and pin_demo(mesh['output']['path']) == mesh['output'],
               'Checked receiver or native-tested output changed')
    return draw, mesh


def native_evidence(output, plan, *, mesh=None):
    playback = checked_playback(output, Path(plan['playback']['path']), Path(plan['seek_plan']['path']))
    result = hud.audit(Path(output['path']), Path(plan['native_hud']['path']), Path(plan['hud_plan']['path']))
    io.require(playback['report'] == plan['playback'] and playback['plan'] == plan['seek_plan']
               and result['native'] == plan['native_hud'] and result['plan'] == plan['hud_plan']
               and result['passed'], 'Native playback and first-person HUD evidence must pass on the same bytes')
    if mesh is not None:
        cases = read_retained(result['plan'])['cases']
        result['inventory'] = hud.inventory_coverage(cases, mesh)
    return playback, result


def replay(source, plan_ref, plan, out, *, rebuild_timing=False):
    fresh_directory(out)
    producer = io.pin(__file__)
    draw, mesh = checked_inputs(source, plan)
    bridge_plan = plan.get('body_bridge')
    io.require(bridge_plan is not None or not rebuild_timing,
               'Source timing regeneration requires a body rebuild plan')
    if bridge_plan is not None:
        checked, _, _ = bridge.checked_inputs(source, bridge_plan, plan['render_gate'])
        io.require(checked['schema'] == bridge.BODY_SCHEMA or not rebuild_timing,
                   'Source timing regeneration requires a body rebuild plan')
    current = plan.get('current_client')
    published = plan if current is None else current
    hud_profile = checked_hud_scope(source, published['hud_plan'], full=current is not None)
    refs = [producer, plan_ref, *(plan[name] for name in sorted(BUILD_FIELDS))]
    if current is not None:
        trial, plants, intents_ref = complete.checked_trials(source, current)
        target = trial['candidate']
        refs.extend([*current.values(), intents_ref, trial['producer'], trial['wire_producer'],
                     io.pin(complete.__file__), io.pin(complete.source_plants.__code__.co_filename)])
    else:
        target = mesh['output']
        refs.extend(plan[name] for name in sorted(PLAN_FIELDS - BUILD_FIELDS))
    playback, hud_report = native_evidence(target, published, mesh=mesh if current is not None else None)
    if current is not None:
        io.require(trial['header_protocol'] == complete.target_protocol(playback['steam_inf']),
                   'Final demo protocol differs from the installed client')
        plant_scores = complete.plant_evidence(plants, read_retained(current['native_plants']), target,
                                                hud_report['client'])
        io.require(set(row['label'] for row in plant_scores) <= set(playback['seek_labels']),
                   'Native seek plan must cover every planted C4 return')
    controls = [(Path(row['demo']['path']), [tuple(sample) for sample in row['samples']])
                for row in mesh['calibration_inputs']]
    io.require(all(pin_demo(path) == row['demo'] for (path, _), row in zip(controls, mesh['calibration_inputs'],
                                                                          strict=True)),
               'Retained bodygroup controls changed')

    out.mkdir()
    draw_dir, mesh_dir = out/'settled-draw', out/'weapon-mesh'
    draw_demo, mesh_demo = draw_dir/'candidate.dem', mesh_dir/'candidate.dem'
    final_dir = out/'current-client'
    render_demo = out/'body-bridge/render-gate/candidate.dem'
    source_path = Path(source['path'])
    success = False
    try:
        gate_ref = plan['render_gate']
        bridge_receipt = None
        if bridge_plan is not None:
            bridge_receipt, gate_ref, output = bridge.rebuild(source, bridge_plan, gate_ref, out/'body-bridge',
                                                             rebuild_timing=rebuild_timing)
            io.require(output['path'] == str(render_demo) and same_demo(output, draw['input']),
                       'Rebuilt body bridge differs from the reviewed draw receiver')
            refs += [bridge_plan, bridge_receipt, gate_ref]
        pawn, _, serial = draw['actor']
        draw_ref, drawn = draw_carry.build(source_path, Path(gate_ref['path']), pawn, serial,
                                          draw['witness']['draw_start'] - 1, draw['edit_from'], draw_dir)
        io.require(same_demo(drawn, mesh['input']), 'Rebuilt draw differs from the verified mesh receiver')
        if bridge_plan is not None:
            retire(render_demo, out)
        legacy = [row['path'] for row in mesh['authored_legacy_models'].values()]
        knife_items = [row['item_def_index'] for row in (mesh['economy_knife_catalog'] or {}).get('items', [])]
        mesh_ref, output = bodygroups.build(source_path, Path(drawn['path']), controls, (), mesh_dir,
                                            discover=True, legacy_models=legacy, economy_knives=knife_items)
        rebuilt = read_retained(mesh_ref)
        io.require(output['path'] == str(mesh_demo) and same_demo(output, mesh['output'])
                   and not rebuilt['unmatched'] and not rebuilt['excluded_creates']
                   and rebuilt['events_preserved'] == mesh['events_preserved']
                   and rebuilt['physical_creates_checked'] == mesh['physical_creates_checked'],
                   'Rebuilt mesh differs from the complete native-tested inventory')
        current_stage = None
        if current is None:
            light_path = out/'light-probe-binding.json'
            light_probes.main([output['path'], '--sha256', output['sha256'], '--out', str(light_path)])
            light_ref = io.pin(light_path)
        else:
            output, current_stage = complete.rebuild(source, output, trial, plants, mesh['events_preserved'],
                                                     final_dir)
            current_stage.update(native_plants=current['native_plants'], plant_returns=plant_scores)
            light_ref = current_stage['light_probe_binding']
        refs.extend(playback[name] for name in ('netcon', 'executable', 'steam_inf'))
        refs.append(hud_report['client'])
        if hud_profile is not None:
            refs.append(hud_profile)
        io.require(all(io.pin(ref['path']) == ref for ref in refs) and pin_demo(source_path) == source
                   and pin_demo(output['path']) == output, 'A presentation input or output changed during replay')
        hud_ref = dump(out/'native-weapon-hud-gate.json', hud_report | {'measured_demo': hud_report['demo'],
                                                                     'demo': output})
        retire(draw_demo, out)
        if current is not None:
            retire(mesh_demo, out)
        receipt = dump(out/'upgrade-receipt.json', dict(
            schema='weapon-presentation-upgrade.v1', producer=producer, plan=plan_ref, source=source,
            input=draw['input'], output=output, body_bridge=bridge_receipt,
            settled_draw=draw_ref, weapon_bodygroups=mesh_ref,
            native_playback=playback, native_weapon_hud=hud_ref, hud_regression_profile=hud_profile,
            light_probe_binding=light_ref, current_client=current_stage,
            events_preserved=mesh['events_preserved'], physical_creates_checked=mesh['physical_creates_checked'],
            intermediate_demos_retired=True, native_playback_qualified=True, native_weapon_hud_qualified=True,
            native_pose_qualified=False, conversion_qualified=False, frames_saved=0, promoted=False))
        success = True
        return receipt, output
    finally:
        if not success:
            for path in (draw_demo, mesh_demo, final_dir/'candidate.dem', render_demo):
                if path.is_file():
                    retire(path, out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path, help='Original 14055/10231 Nuke demo')
    parser.add_argument('--weapon-presentation', required=True, type=Path, metavar='PLAN')
    parser.add_argument('--regenerate-timing', action='store_true',
                        help='Regenerate original weapon timing before rebuilding the full-match body and presentation')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        plan_ref, plan = document(args.weapon_presentation)
        receipt, output = replay(pin_demo(args.demo), plan_ref, plan, args.out, rebuild_timing=args.regenerate_timing)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Weapon presentation build failed: {error}\n')
    print(json.dumps(dict(receipt=receipt, output=output)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
