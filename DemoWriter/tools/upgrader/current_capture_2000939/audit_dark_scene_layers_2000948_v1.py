"""Compare reversible renderer switches at the same camera in two Nuke demos."""

import argparse
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .audit_dark_scene_render_controls_2000948_v1 import read_control, render_variants
from .capture_fixed_camera_source_plan_2000948_v1 import DEPENDENCIES
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .readonly_fixed_camera_lighting_2000948_v2 import shared_edges
from .readonly_indirect_window_2000948_v1 import THRESHOLD
from .readonly_observer_modes_2000948_v1 import IN_EYE, validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_viewmodel_window_2000948_v1 import difference
from .readonly_weapon_identity_2000948_v1 import weapon_identity


OVERRIDES = dict(r_csgo_render_translucent='0', r_draw3dskybox='0', r_shadows='0', r_ssao='0',
                 r_directlighting='0', r_csgo_enable_tonemapping='0', r_csgo_gpu_culling='0',
                 r_drawworld='0')
GEOMETRY_OVERRIDES = dict(mat_wireframe='1', mat_overdraw='1', r_drawparticles='0')


def measure(candidate, stock):
    baseline, repeat, restored, left_variants = candidate
    control, control_repeat, control_restored, right_variants = stock
    stable = ((difference(baseline, repeat) <= THRESHOLD)
              & (difference(baseline, restored) <= THRESHOLD)
              & (difference(control, control_repeat) <= THRESHOLD)
              & (difference(control, control_restored) <= THRESHOLD))
    stable[:70] = stable[-50:] = False
    stable[:, :60] = stable[:, -60:] = False
    dark = stable & (baseline.max(axis=2) < THRESHOLD) & (control.max(axis=2) >= 32)
    result = {}
    for name in sorted(left_variants.keys() & right_variants.keys()):
        left, left_repeat = left_variants[name]
        right, right_repeat = right_variants[name]
        common = (stable & (difference(left, left_repeat) <= THRESHOLD)
                  & (difference(right, right_repeat) <= THRESHOLD))
        focus = dark & common
        left_changed = difference(baseline, left) > THRESHOLD
        right_changed = difference(control, right) > THRESHOLD
        left_visible = left.max(axis=2) >= 32
        right_dark = right.max(axis=2) < THRESHOLD
        result[name] = dict(
            stable_pixels=int(common.sum()), dark_mask_stable=int(focus.sum()),
            candidate_scene_changed=int((common & left_changed).sum()),
            stock_scene_changed=int((common & right_changed).sum()),
            candidate_dark_mask_changed=int((focus & left_changed).sum()),
            stock_dark_mask_changed=int((focus & right_changed).sum()),
            candidate_becomes_visible=int((focus & left_visible).sum()),
            stock_becomes_near_black=int((focus & right_dark).sum()),
            pair_within_8=int((focus & (difference(left, right) <= THRESHOLD)).sum()),
            frame_edges=shared_edges(left, right, common),
        )
    return dict(common_baseline=int(stable.sum()), dark_baseline=int(dark.sum()), controls=result)


def run_view(out, options, point, tick, position, demo, overrides):
    images = []

    def probe(process, send, read, label):
        io.require(label == tick, 'Exact localized label required')
        opaque, _ = read_control(send, read, 'r_csgo_render_opaque')
        io.require(opaque == '1', 'Normal opaque rendering required')
        try:
            pose, normal, restored, variants, settings, reads = render_variants(
                process, send, read, point, position, overrides=overrides)
        finally:
            if '--control-recording' in options:
                exchange(send, read, ['demo_timescale 1'])
        io.require(pose['actual'] == position, 'Exact localized camera required')
        images.extend([*normal, restored, variants])
        return dict(placement=pose, controls=settings, opaque=opaque, memory_reads=reads, frames_saved=0,
                    controls_restored=True)

    code = capture(['--out', str(out), '--exact-seek', '--fast', '--fps-limit', '60',
                    '--observer-modes', str(IN_EYE), *options],
                   reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__),
                   adapter_dependencies=[*DEPENDENCIES, Path(render_variants.__code__.co_filename)],
                   task_readers={'identity': weapon_identity}, console_control=Control(1),
                   exact_seek_waiter=wait_exact_seek, paused_render_probe=probe)
    io.require(code == 0, f'Native renderer diagnostic failed. See {out / "result.json"}')
    ref, native = document(out/'result.json')
    sample, = native['samples']
    io.require(native['demo'] == demo and native['modules']['client.dll']['sha256'] == CLIENT_SHA
               and not native['failures'] and native['frames_saved'] == native['process_exit_code'] == 0
               and all(native[key] for key in ('owned_process_closed', 'alias_removed', 'source_unchanged',
                       'runtime_unchanged', 'demo_prediction_control_restored', 'fps_limit_controls_restored',
                       'adapter_sources_unchanged'))
               and sample['actual_paused_console_label'] == tick and sample['console_label_stable']
               and sample['observer_target_bracketed'] and sample['render_probe']['controls_restored'],
               'Closed and restored exact playback required')
    return ref, images, sample['render_probe']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--mode', choices=('layers', 'geometry'), default='layers')
    parser.add_argument('--fps-restore-from', type=Path)
    args = parser.parse_args(argv)
    overrides = OVERRIDES if args.mode == 'layers' else GEOMETRY_OVERRIDES
    fresh_directory(args.out)
    ref, reference = document(args.reference)
    match_ref, match = document(reference['matched_comparison']['path'])
    plan_ref, plan = document(reference['source_plan']['path'])
    control_ref, control = document(match['control']['path'])
    playback_ref, playback = document(match['control_playback']['path'])
    dark = reference['largest_dark_region']
    a, b, position = dark['candidate_tick'], dark['genuine_tick'], dark['camera']
    point, = [row for row in plan['points'] if row['tick'] == a]
    local = control['local_player']
    player = playback['follow_player']
    io.require(reference['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1'
               and reference['client_sha256'] == CLIENT_SHA and (a, b) == (151457, 1519)
               and match_ref == reference['matched_comparison'] and plan_ref == reference['source_plan']
               and control_ref == match['control'] and playback_ref == match['control_playback']
               and plan['candidate'] == reference['demo'] and pin_map(reference['map']['path']) == reference['map'],
               'Exact paired scene lineage required')
    args.out.mkdir()
    recovery = ['--fps-restore-from', str(args.fps_restore_from)] if args.fps_restore_from else []
    c_ref, c_frames, c_probe = run_view(
        args.out/'candidate', ['--source-weapon-plan', plan_ref['path'], '--opening-tick', '0',
                              '--seek-timescale', '.01', '--paired-owner-inventory',
                              '--weapon-identity', '--probe-ticks', str(a), *recovery],
        point, a, position, reference['demo'], overrides)
    g_ref, g_frames, g_probe = run_view(
        args.out/'stock', ['--control-recording', control_ref['path'], '--follow-player', player,
                          '--only-pawn', str(local['pawn_index']), '--ticks', str(b)],
        dict(player=player, pawn_wire_handle=local['pawn_wire_handle']), b, position, control['recorded_demo'], overrides)
    io.require(pin_map(reference['map']['path']) == reference['map'], 'Installed map changed')
    result = dict(schema='independent-dark-scene-layers.2000948.v1', producer=io.pin(__file__),
                  reference=ref, map=reference['map'], camera=position, candidate_tick=a, stock_tick=b, mode=args.mode,
                  candidate=c_ref, stock=g_ref, candidate_controls=c_probe['controls'],
                  stock_controls=g_probe['controls'], memory_reads=c_probe['memory_reads']+g_probe['memory_reads'],
                  frames_saved=0, measurement=measure(c_frames, g_frames))
    with (args.out/'result.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write('\n')
    print(io.pin(args.out/'result.json'), flush=True)


if __name__ == '__main__':
    main()
