"""Rebuild the audited r22 body and held-weapon presentation in one invocation."""

import argparse
import json
import math
from pathlib import Path
import subprocess

from . import audit_weapon_hud_regression_v1 as hud
from . import replay_current_body_chain_v1 as body
from . import restore_movement_render_gate_v1 as render_gate
from . import restore_weapon_bodygroups_v1 as meshes
from . import validate_light_probe_binding_v1 as light_probes
from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .check_native_playback_receipt_v1 import checked_playback
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document


SCHEMA = 'verified-r22-weapon-presentation-chain.v2'
SOURCE_SHA = '0B21DFAEBA3FE50AB26F3F548D6D6B2DB8639627BEAE370D9930A628B8B180E8'
HUD_PLAN = Path(__file__).with_name('profiles') / 'first_person_regression_r22_nuke.json'
PHOENIX = 'agents/models/tm_phoenix/tm_phoenix.vmdl'
C4_MODEL = 'weapons/models/c4/weapon_c4.vmdl'
AWP_MODEL = 'weapons/models/awp/weapon_snip_awp.vmdl'


def checked_mesh(mesh, source, events, count):
    io.require(mesh['schema'] == 'weapon-bodygroups-upgrade.v1' and mesh['source'] == source
               and mesh['discovery'] is True and not mesh['unmatched'] and not mesh['excluded_creates']
               and mesh['physical_creates_checked'] == len(mesh['choices']) == count > 0
               and mesh['events_preserved'] == events > 0 and all(row['value'] for row in mesh['choices']),
               'Complete same-source r22 weapon creation evidence required')


def chase_attachment(data, expected_demo, client, edge):
    report = data['continuous_opening']
    rows = report['samples']
    io.require(data['demo'] == expected_demo and data['state'] == 'observations_collected'
               and not data['failures'] and data['owned_process_closed'] and data['process_exit_code'] == 0
               and data['alias_removed'] and data['source_unchanged'] and data['runtime_unchanged']
               and data['adapter_sources_unchanged'] and data['demo_prediction_control_restored']
               and data['frames_saved'] == data['process_memory_writes'] == data['engine_function_calls'] == 0
               and not data['dll_injection'] and data['modules']['client.dll']['sha256'] == client['sha256'],
               'Closed native chase evidence must bind the same demo and client')
    io.require(report['prediction'] == 1 and report['edge'] == edge
               and report['entry']['stable_paused_label'] and report['entry']['destination'] == edge - 12
               and [row['label'] for row in rows] == [t for t in range(edge-4, edge+13) for _ in range(4)]
               and all(b['frame'] == a['frame']+1 for a, b in zip(rows, rows[1:]))
               and [r['item'] for r in rows] == [49]*16 + [9]*52
               and [r['held'] for r in rows] == [report['expected_knife']]*16 + [report['expected_rifle']]*52
               and [r['weapon_model'] for r in rows] == [C4_MODEL]*16 + [AWP_MODEL]*52
               and all(r['pawn_model'] == PHOENIX for r in rows),
               'Chase evidence must cover every predicted C4-to-AWP frame and the exact item switch')
    io.require(all(r['render'] == {'pawn': 1, 'weapon': 1} and r['marker'] == 1
                   and math.isfinite(r['attachment_distance']) and r['attachment_distance'] >= 0 for r in rows),
               'A chase frame lacks rendered pawn or weapon attachment evidence')
    return max(row['attachment_distance'] for row in rows)


def replay(source, plan_ref, plan, out, *, rebuild_timing=False):
    out = fresh_directory(out)
    io.require(source['sha256'] == SOURCE_SHA, 'Reviewed original r22 source required')
    fields = {'schema', 'body', 'meshes', 'render_gate', 'playback', 'seeks', 'native_hud',
              'native_chase', 'chase_control'}
    io.require(plan.get('schema') == SCHEMA and plan.keys() == fields, 'Verified r22 presentation plan required')
    producer = io.pin(__file__)
    body_plan = body.read_retained(plan['body'])
    mesh = body.read_retained(plan['meshes'])
    io.require(body_plan['schema'] == body.SCHEMA and 'prediction_repair' not in body_plan,
               'The reviewed r22 mesh receiver requires the body publication')
    _, _, _, publication, _, events = body.checked_inputs(source, body_plan)
    checked_mesh(mesh, source, events, mesh['physical_creates_checked'])
    mesh_target = mesh['output']
    io.require(body.same_demo(mesh['input'], publication['candidate']) and pin_demo(mesh_target['path']) == mesh_target,
               'Reviewed r22 mesh receiver or mesh output differs')
    render = body.read_retained(plan['render_gate'])
    target = render['output']
    io.require(render['schema'] == 'movement-render-gate-upgrade.v1' and render['source'] == source
               and body.same_demo(render['input'], mesh_target) and render['events_preserved'] == events
               and render['verified_marker_fields'] > 0 and pin_demo(target['path']) == target
               and pin_demo(render['reference']['path']) == render['reference'],
               'Reviewed r22 render gate must follow the exact weapon mesh output')
    playback = checked_playback(target, Path(plan['playback']['path']), Path(plan['seeks']['path']))
    hud_report = hud.audit(Path(target['path']), Path(plan['native_hud']['path']), HUD_PLAN)
    io.require(playback['report'] == plan['playback'] and playback['plan'] == plan['seeks']
               and hud_report['native'] == plan['native_hud'],
               'Native playback and first-person evidence must bind the same r22 output')
    if not hud_report['passed']:
        failed = {row['label']: [key for key, passed in row['checks'].items() if not passed]
                  for row in hud_report['rows'] if not row['passed']}
        raise ValueError(f'Native first-person evidence must pass for every r22 hold: {failed}')
    body_seeks = body.read_retained(body_plan['seeks'])
    io.require(playback['opening_tick'] == body_seeks['opening_tick'] == 1 and
               {*body_seeks['labels'], 1735, 5268} <= set(playback['seek_labels']),
               'The r22 playback plan must include the body checkpoint and weapon seeks')
    control = body.read_retained(plan['chase_control'])
    control_demo = control['demo']
    io.require(control['recording_provenance']['kind'] == 'genuine'
               and control['recording_provenance']['demo'] == control_demo
               and pin_demo(control_demo['path']) == control_demo and 6091 in playback['seek_labels'],
               'Genuine chase control and the r22 plant-return seek required')
    stock_peak = chase_attachment(control, control_demo, hud_report['client'], 1124)
    native_chase = body.read_retained(plan['native_chase'])
    window = native_chase['continuous_opening']
    io.require(window['roster']['wire'] == 13877391 and window['expected_knife'] == 13631990
               and window['expected_rifle'] == 14107372, 'Original r22 chase pawn and weapon generations required')
    peak = chase_attachment(native_chase, target, hud_report['client'], 6091)
    io.require(peak <= stock_peak + .2, 'The r22 chase attachment peak exceeds the genuine control margin')
    chase = dict(report=plan['native_chase'], control=plan['chase_control'], frames=68, edge=6091,
                 peak=peak, stock_peak=stock_peak, margin=.2)
    controls = [(Path(row['demo']['path']), [tuple(sample) for sample in row['samples']])
                for row in mesh['calibration_inputs']]
    io.require(all(pin_demo(path) == row['demo'] for (path, _), row in zip(controls, mesh['calibration_inputs'],
                                                                          strict=True)),
               'Retained bodygroup controls changed')
    calibration = mesh['calibration_receipt']
    io.require(io.pin(calibration['path']) == calibration, 'Retained calibration receipt changed')
    legacy = [row['path'] for row in mesh['authored_legacy_models'].values()]
    knives = [row['item_def_index'] for row in (mesh['economy_knife_catalog'] or {}).get('items', [])]

    out.mkdir()
    body_demo = out/'body-stage/body/candidate.dem'
    mesh_demo = out/'weapon-presentation/candidate.dem'
    final = out/'movement-render/candidate.dem'
    success = False
    try:
        body_path, receiver = body.replay(source, plan['body'], body_plan, out/'body-stage',
                                          rebuild_timing=rebuild_timing)
        io.require(receiver['path'] == str(body_demo) and body.same_demo(receiver, mesh['input']),
                   'Rebuilt r22 body differs from the reviewed mesh receiver')
        mesh_ref, output = meshes.build(Path(source['path']), body_demo, controls, (), mesh_demo.parent,
                                        discover=True, legacy_models=legacy, economy_knives=knives,
                                        calibration_receipt=calibration)
        rebuilt = body.read_retained(mesh_ref)
        checked_mesh(rebuilt, source, events, mesh['physical_creates_checked'])
        io.require(output['path'] == str(mesh_demo) and body.same_demo(output, mesh_target),
                   'Rebuilt r22 mesh output differs from the native-tested demo')
        render_ref, output = render_gate.build(Path(source['path']), mesh_demo, Path(render['reference']['path']),
                                               final.parent)
        actual = body.read_retained(render_ref)
        io.require(output['path'] == str(final) and body.same_demo(output, target)
                   and actual['verified_marker_fields'] == render['verified_marker_fields']
                   and actual['events_preserved'] == events,
                   'Rebuilt r22 render gate differs from the native-tested demo')
        retire(mesh_demo, out)
        light = out/'light-probe-binding.json'
        light_probes.main([str(final), '--sha256', output['sha256'], '--out', str(light)])
        refs = [producer, plan_ref, *(plan[name] for name in sorted(plan.keys() - {'schema'})), calibration,
                hud_report['client'], hud_report['plan'], *(playback[k] for k in ('netcon', 'executable', 'steam_inf'))]
        io.require(all(io.pin(ref['path']) == ref for ref in refs) and pin_demo(final) == output
                   and pin_demo(source['path']) == source, 'A rebuild input or output changed')
        hud_ref = dump(out/'native-weapon-hud-gate.json', hud_report | {'measured_demo': hud_report['demo'],
                                                                     'demo': output})
        retire(body_demo, out)
        receipt = dump(out/'upgrade-receipt.json', dict(
            schema='r22-weapon-presentation-upgrade.v1', producer=producer, plan=plan_ref, source=source,
            body_stage=io.pin(body_path), output=output, weapon_bodygroups=mesh_ref,
            events_preserved=events, physical_creates_checked=rebuilt['physical_creates_checked'],
            light_probe_binding=io.pin(light), native_playback=playback, native_weapon_hud=hud_ref,
            timing_regenerated=rebuild_timing, render_gate=render_ref, native_chase_attachment=chase,
            native_playback_qualified=True, native_weapon_hud_qualified=True,
            native_pose_qualified=False, conversion_qualified=False, frames_saved=0, promoted=False))
        success = True
        return receipt, output
    finally:
        if not success:
            for path in dict.fromkeys((body_demo, mesh_demo, final)):
                if path.is_file():
                    retire(path, out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path)
    parser.add_argument('--r22-weapon-presentation', required=True, type=Path, metavar='PLAN')
    parser.add_argument('--regenerate-timing', action='store_true')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        plan_ref, plan = document(args.r22_weapon_presentation)
        receipt, output = replay(pin_demo(args.demo), plan_ref, plan, args.out, rebuild_timing=args.regenerate_timing)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'r22 presentation build failed: {error}\n')
    print(json.dumps(dict(receipt=receipt, output=output)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
