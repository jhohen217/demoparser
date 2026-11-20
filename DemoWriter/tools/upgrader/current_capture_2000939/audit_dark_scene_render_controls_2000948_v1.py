"""Isolate the dark region with renderer controls in an owned paused CS2 client."""

import argparse
import json
from pathlib import Path
import re

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .capture_fixed_camera_source_plan_2000948_v1 import DEPENDENCIES, capture_views
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .follow_observer_target_v1 import follow
from .owned_demo_prediction_2000947_v1 import Control
from .owned_frame_time_2000943_v1 import exchange
from .owned_window_pixels_v1 import read_window
from .readonly_fixed_camera_lighting_2000948_v2 import (
    boolean, camera, place_camera, stable_pixels,
)
from .readonly_indirect_window_2000948_v1 import THRESHOLD, regional_change
from .readonly_observer_modes_2000948_v1 import IN_EYE, validate_observer_modes
from .readonly_pose_2000948_v1 import CLIENT_SHA, OwnedReader
from .readonly_viewmodel_window_2000948_v1 import difference, rgb
from .readonly_weapon_identity_2000948_v1 import weapon_identity


RENDER_OVERRIDES = dict(r_drawcsplayers='0', r_csgo_render_decals='0', r_drawdecals='0',
                        mat_fullbright='1')


def read_control(send, read, name):
    reply = exchange(send, read, [name])
    match = re.findall(r'(?m)^\s*'+re.escape(name)+r'\s*=\s*(true|false|[0-9]+)\s*$', reply)
    if len(match) != 1:
        return None, reply.strip()[-280:]
    return {'true':'1', 'false':'0'}.get(match[0], match[0]), None


def render_variants(process, send, read, point, position, *, overrides=None):
    player, wire = point['player'], point['pawn_wire_handle']
    names = ('spec_autodirector', 'cl_drawhud', 'r_drawviewmodel', 'sv_cheats')
    original = {name: boolean(send, read, name) for name in names}
    native = OwnedReader(process)
    variants, settings = {}, {}
    memory_reads = 0

    def neutral(name, value):
        exchange(send, read, [f'{name} {int(value)}'])
        io.require(boolean(send, read, name) == value, f'Owned console refused {name}')

    def snap(*, allow_blank=False):
        nonlocal memory_reads
        io.require(camera(send, read) == position, 'Camera drifted')
        frame = rgb(read_window(process))
        io.require(allow_blank or int(frame.max()) >= 32, 'Owned window is blank')
        memory_reads += 1
        return frame

    try:
        before = native.observer_target()
        io.require(before['mode'] == IN_EYE and before['target_wire_handle'] == wire,
                   'Expected exact source-planned observer target')
        try:
            exchange(send, read, ['demo_timescale 1'])
            for name in names[:3]:
                neutral(name, False)
            placed = place_camera(send, read, player, position)
            io.require(placed['actual'] == position and boolean(send, read, 'r_indirectlighting'),
                       'Original camera and normal lighting required')
            baseline = snap(), snap()
            if not original['sv_cheats']:
                neutral('sv_cheats', True)
            for name, value in (RENDER_OVERRIDES if overrides is None else overrides).items():
                old, detail = read_control(send, read, name)
                settings[name] = dict(original=old, requested=value)
                if old in (None, value):
                    settings[name]['unavailable'] = detail if old is None else 'Already at requested value'
                    continue
                try:
                    exchange(send, read, [f'{name} {value}'])
                    actual, detail = read_control(send, read, name)
                    settings[name]['actual'] = actual
                    if actual == value:
                        read(.6)
                        allow_blank = name == 'r_drawworld' and value == '0'
                        variants[name] = (snap(allow_blank=allow_blank), snap(allow_blank=allow_blank))
                    else:
                        settings[name]['unavailable'] = detail or 'Requested value not applied'
                finally:
                    exchange(send, read, [f'{name} {old}'])
                    actual, _ = read_control(send, read, name)
                    io.require(actual == old, f'Could not restore {name}')
                    settings[name]['restored'] = True
            if not original['sv_cheats']:
                neutral('sv_cheats', False)
            read(.6)
            restored_frame = snap()
        finally:
            try:
                for name, value in reversed(list(original.items())):
                    if boolean(send, read, name) != value:
                        neutral(name, value)
            finally:
                try:
                    selection = follow(send, read, native.observer_target,
                                       player=player, mode=IN_EYE, wire=wire)
                    io.require(selection['witness']['target_full_handle'] == before['target_full_handle'],
                               'Original spectator lifetime required after render controls')
                finally:
                    exchange(send, read, ['demo_timescale .01'])
    finally:
        native.close()
    return placed, baseline, restored_frame, variants, settings, memory_reads


def measure_variants(baseline, restored_frame, variants, genuine):
    first, repeat = baseline
    common = stable_pixels(genuine) & (difference(first, repeat) <= THRESHOLD)
    common &= difference(first, restored_frame) <= THRESHOLD
    dark = common & (first.max(axis=2) < THRESHOLD) & (genuine[0].max(axis=2) >= 32)
    report = {}
    for name, (variant, variant_repeat) in variants.items():
        stable = difference(variant, variant_repeat) <= THRESHOLD
        mask = dark & stable
        report[name] = dict(dark_pixels_stable=int(mask.sum()),
                            dark_pixels_still_near_black=int((mask & (variant.max(axis=2) < THRESHOLD)).sum()),
                            dark_pixels_visible=int((mask & (variant.max(axis=2) >= 32)).sum()),
                            dark_pixels_matching_genuine=int(
                                (mask & (difference(variant, genuine[0]) <= THRESHOLD)).sum()),
                            stable_scene_changes=int((stable & common & (difference(first, variant) > THRESHOLD)).sum()),
                            local_response=regional_change(first, variant, mask))
    return dict(common_stable=int(common.sum()), dark_pixels=int(dark.sum()), variants=report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--response', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    response_ref, response = document(args.response)
    io.require(response['schema'] == 'independent-nuke-dark-region-response.2000948.v1'
               and response['client_sha256'] == CLIENT_SHA, 'Exact localized response required')
    ref, reference = document(response['reference']['path'])
    match_ref, match = document(reference['matched_comparison']['path'])
    plan_ref, plan = document(reference['source_plan']['path'])
    control_ref, control = document(match['control']['path'])
    playback_ref, playback = document(match['control_playback']['path'])
    a, b = response['candidate_tick'], response['genuine_ticks'][0]
    position = response['position']
    point, = [row for row in plan['points'] if row['tick'] == a]
    local = control['local_player']
    player = playback['follow_player']
    io.require(ref == response['reference'] and match_ref == reference['matched_comparison']
               and plan_ref == reference['source_plan'] and plan['candidate'] == reference['demo']
               and control_ref == match['control'] and playback_ref == match['control_playback']
               and (a,b) == (151457,1519) and position == reference['largest_dark_region']['camera']
               and pin_map(reference['map']['path']) == reference['map'], 'Exact dark region inputs required')
    args.out.mkdir()
    outputs = {}

    def probe(process, send, read, label):
        io.require(label == a, 'Exact dark region label required')
        placement, baseline, restored, variants, settings, reads = render_variants(
            process, send, read, point, position)
        outputs.update(baseline=baseline, restored=restored, variants=variants)
        return dict(label=label, placement=placement, settings=settings, frames_saved=0,
                    controls_restored=True, memory_reads=reads)

    candidate_out = args.out/'candidate'
    code = capture(
        ['--out', str(candidate_out), '--exact-seek', '--fast', '--fps-limit', '60',
         '--observer-modes', '2', '--source-weapon-plan', plan_ref['path'], '--opening-tick', '0',
         '--seek-timescale', '.01', '--weapon-identity', '--paired-owner-inventory', '--probe-ticks', str(a)],
        reader_class=OwnedReader, observer_validator=validate_observer_modes, capture_family='2000948',
        adapter_source=Path(__file__), adapter_dependencies=DEPENDENCIES,
        task_readers={'identity':weapon_identity}, console_control=Control(1),
        exact_seek_waiter=wait_exact_seek, paused_render_probe=probe,
    )
    io.require(code == 0, f'Native render controls failed. See {candidate_out / "result.json"}')
    candidate_ref, candidate = document(candidate_out/'result.json')
    sample, = candidate['samples']
    io.require(candidate['demo'] == reference['demo'] and candidate['frames_saved'] == 0
               and candidate['process_exit_code'] == 0 and not candidate['failures']
               and all(candidate[k] for k in ('owned_process_closed','alias_removed',
                   'source_unchanged','original_source_unchanged','source_plan_unchanged',
                   'runtime_unchanged','fps_limit_controls_restored','demo_prediction_control_restored'))
               and sample['actual_paused_console_label'] == a and sample['console_label_stable']
               and sample['observer_target_bracketed'] and sample['render_probe']['controls_restored'],
               'Exact closed and restored conversion view required')
    genuine_ref, genuine, views = capture_views(
        args.out/'genuine', ['--control-recording', control_ref['path'], '--follow-player', player,
                            '--only-pawn', str(local['pawn_index']), '--ticks', str(b)],
        {b: (player, local['pawn_wire_handle'])}, {b: position},
    )
    io.require(genuine['demo'] == control['recorded_demo'] and views[b][0]['actual'] == position,
               'Exact control view required')
    result = dict(schema='independent-nuke-dark-region-render-controls.2000948.v1',
                  producer=io.pin(__file__), response=response_ref, candidate=candidate_ref,
                  genuine=genuine_ref, camera=position, candidate_tick=a, genuine_tick=b,
                  controls=sample['render_probe']['settings'], frames_saved=0,
                  measurements=measure_variants(outputs['baseline'], outputs['restored'],
                                                outputs['variants'], views[b][1]))
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)


if __name__ == '__main__':
    main()
