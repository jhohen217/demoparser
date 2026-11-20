"""Compare the localized scene with fullbright applied to both recordings."""

import argparse
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .audit_dark_scene_render_controls_2000948_v1 import render_variants
from .capture_fixed_camera_source_plan_2000948_v1 import DEPENDENCIES
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .readonly_fixed_camera_lighting_2000948_v2 import shared_edges
from .readonly_indirect_window_2000948_v1 import THRESHOLD, regional_change
from .readonly_observer_modes_2000948_v1 import IN_EYE, validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_viewmodel_window_2000948_v1 import difference
from .readonly_weapon_identity_2000948_v1 import weapon_identity


def measure_pair(candidate, genuine):
    left, left_repeat, left_restored, left_full, left_full_repeat = candidate
    right, right_repeat, right_restored, right_full, right_full_repeat = genuine
    stable = ((difference(left,left_repeat)<=THRESHOLD) & (difference(right,right_repeat)<=THRESHOLD)
              & (difference(left,left_restored)<=THRESHOLD) & (difference(right,right_restored)<=THRESHOLD)
              & (difference(left_full,left_full_repeat)<=THRESHOLD)
              & (difference(right_full,right_full_repeat)<=THRESHOLD))
    stable[:70] = False
    stable[-50:] = False
    stable[:,:60] = False
    stable[:,-60:] = False
    dark = stable & (left.max(axis=2)<THRESHOLD) & (right.max(axis=2)>=32)
    return dict(stable_pixels=int(stable.sum()), dark_pixels=int(dark.sum()),
                scene_edges_normal=shared_edges(left,right,stable),
                scene_edges_fullbright=shared_edges(left_full,right_full,stable),
                dark_pixels_equal_fullbright=int((dark & (difference(left_full,right_full)<=THRESHOLD)).sum()),
                dark_pixels_both_visible_fullbright=int(
                    (dark & (left_full.max(axis=2)>=32) & (right_full.max(axis=2)>=32)).sum()),
                dark_pixels_converted_still_dark=int((dark & (left_full.max(axis=2)<THRESHOLD)).sum()),
                dark_pixels_genuine_dark_fullbright=int((dark & (right_full.max(axis=2)<THRESHOLD)).sum()),
                dark_region_normal=regional_change(left,right,dark),
                dark_region_fullbright=regional_change(left_full,right_full,dark))


def run_view(out, options, point, tick, position, demo):
    outputs = []

    def probe(process, send, read, label):
        io.require(label == tick, 'Exact localized tick required')
        try:
            pose, normal, restored, variants, states, reads = render_variants(
                process, send, read, point, position)
        finally:
            if '--control-recording' in options:
                exchange(send,read,['demo_timescale 1'])
        io.require(pose['actual'] == position and 'mat_fullbright' in variants
                   and states['mat_fullbright']['restored'], 'Exact camera and reversible fullbright required')
        outputs.extend([*normal, restored, *variants['mat_fullbright']])
        return dict(placement=pose, controls=states, memory_reads=reads, frames_saved=0,
                    controls_restored=True)

    code = capture(['--out',str(out),'--exact-seek','--fast','--fps-limit','60',
                    '--observer-modes',str(IN_EYE),*options],
                   reader_class=OwnedReader, observer_validator=validate_observer_modes,
                   capture_family='2000948', adapter_source=Path(__file__),
                   adapter_dependencies=[*DEPENDENCIES, Path(render_variants.__code__.co_filename)],
                   task_readers={'identity':weapon_identity}, console_control=Control(1),
                   exact_seek_waiter=wait_exact_seek, paused_render_probe=probe)
    io.require(code == 0, f'Fullbright playback failed. See {out / "result.json"}')
    ref, native = document(out/'result.json')
    sample, = native['samples']
    io.require(native['demo'] == demo and native['modules']['client.dll']['sha256'] == CLIENT_SHA
               and not native['failures'] and native['frames_saved'] == native['process_exit_code'] == 0
               and all(native[k] for k in ('owned_process_closed','alias_removed','source_unchanged',
                   'runtime_unchanged','demo_prediction_control_restored','fps_limit_controls_restored',
                   'adapter_sources_unchanged'))
               and sample['actual_paused_console_label'] == tick and sample['console_label_stable']
               and sample['observer_target_bracketed'] and sample['render_probe']['controls_restored'],
               'Equivalent restored owned fullbright playback required')
    return ref, outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference','out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    ref, reference = document(args.reference)
    io.require(reference['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1'
               and reference['client_sha256'] == CLIENT_SHA, 'Exact localized scene reference required')
    match_ref, match = document(reference['matched_comparison']['path'])
    plan_ref, plan = document(reference['source_plan']['path'])
    control_ref, control = document(match['control']['path'])
    playback_ref, playback = document(match['control_playback']['path'])
    dark = reference['largest_dark_region']
    a,b,position = dark['candidate_tick'],dark['genuine_tick'],dark['camera']
    point, = [p for p in plan['points'] if p['tick'] == a]
    local = control['local_player']
    player = playback['follow_player']
    io.require(match_ref == reference['matched_comparison'] and plan_ref == reference['source_plan']
               and control_ref == match['control'] and playback_ref == match['control_playback']
               and plan['candidate'] == reference['demo'] and (a,b) == (151457,1519)
               and pin_map(reference['map']['path']) == reference['map'],
               'Exact paired scene lineage required')
    args.out.mkdir()
    c_ref,c_frames = run_view(
        args.out/'candidate', ['--source-weapon-plan',plan_ref['path'],'--opening-tick','0',
                              '--seek-timescale','.01','--paired-owner-inventory',
                              '--weapon-identity','--probe-ticks',str(a)],
        point,a,position,reference['demo'])
    g_ref,g_frames = run_view(
        args.out/'genuine', ['--control-recording',control_ref['path'],'--follow-player',player,
                            '--only-pawn',str(local['pawn_index']),'--ticks',str(b)],
        dict(player=player,pawn_wire_handle=local['pawn_wire_handle']),b,position,control['recorded_demo'])
    io.require(pin_map(reference['map']['path']) == reference['map'], 'Installed map changed')
    result = dict(schema='independent-dark-scene-fullbright-pair.2000948.v1', producer=io.pin(__file__),
                  reference=ref, position=position, candidate_tick=a, genuine_tick=b,
                  candidate=c_ref, genuine=g_ref, frames_saved=0,
                  measurement=measure_pair(c_frames,g_frames))
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(io.pin(path),flush=True)


if __name__ == '__main__':
    main()
