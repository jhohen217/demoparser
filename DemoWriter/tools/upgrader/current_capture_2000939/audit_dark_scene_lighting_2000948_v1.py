"""Measure the indirect-light response of the localized independent Nuke dark region."""

import argparse
import json
from pathlib import Path

import numpy as np

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..demo_file_io_v1 import pin_demo
from ..dockcase_output_path_v1 import fresh_directory
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .capture_fixed_camera_source_plan_2000948_v1 import capture_views
from .readonly_fixed_camera_lighting_2000948_v2 import compare, stable_pixels
from .readonly_indirect_window_2000948_v1 import THRESHOLD, regional_change
from .readonly_viewmodel_window_2000948_v1 import difference


def dark_pixel_response(candidate, genuine, other_genuine):
    """Compare only pixels whose three inputs independently pass the stability checks."""
    common = stable_pixels(candidate) & stable_pixels(genuine) & stable_pixels(other_genuine)
    candidate_on, candidate_off = candidate[0], candidate[2]
    genuine_on, genuine_off = genuine[0], genuine[2]
    other_on, other_off = other_genuine[0], other_genuine[2]
    primary = common & (candidate_on.max(axis=2) < THRESHOLD) & (genuine_on.max(axis=2) >= 32)
    both = primary & (other_on.max(axis=2) >= 32)
    same_controls = difference(genuine_on, other_on) <= THRESHOLD
    candidate_stays_dark = candidate_off.max(axis=2) < THRESHOLD
    candidate_already_at_control_off = ((difference(candidate_on, genuine_off) <= THRESHOLD)
                                        & (difference(candidate_on, other_off) <= THRESHOLD))
    either_response = ((difference(genuine_on, genuine_off) > THRESHOLD)
                       | (difference(other_on, other_off) > THRESHOLD))
    both_fall_below_visible = (genuine_off.max(axis=2) < 32) & (other_off.max(axis=2) < 32)

    def region(mask):
        ys, xs = np.nonzero(mask)
        bounds = [int(xs.min()), int(ys.min()), int(xs.max())+1, int(ys.max())+1] if xs.size else None
        return dict(pixels=int(mask.sum()), box_xyxy=bounds)

    strongest = both & same_controls
    return dict(
        common_stable=int(common.sum()), primary_dark=region(primary), dark_against_both=region(both),
        dark_against_agreeing_controls=region(strongest),
        candidate_stays_near_black=int((strongest & candidate_stays_dark).sum()),
        either_control_changes_with_indirect=int((strongest & either_response).sum()),
        both_controls_below_visible_without_indirect=int((strongest & both_fall_below_visible).sum()),
        candidate_matches_both_controls_without_indirect=int(
            (strongest & candidate_already_at_control_off).sum()),
        local_candidate=regional_change(candidate_on, candidate_off, strongest),
        local_genuine=regional_change(genuine_on, genuine_off, strongest),
        local_other_genuine=regional_change(other_on, other_off, strongest),
        controls=regional_change(genuine_on, other_on, both),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    reference_ref, reference = document(args.reference)
    io.require(reference['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1',
               'An audited independent Nuke localization is required')
    darkness = reference['largest_dark_region']
    a, b = darkness['candidate_tick'], darkness['genuine_tick']
    other = 1670
    position = darkness['camera']
    prior_ref, prior = document(reference['matched_comparison']['path'])
    plan_ref, plan = document(reference['source_plan']['path'])
    control_ref, control = document(prior['control']['path'])
    playback_ref, playback = document(prior['control_playback']['path'])
    point, = [row for row in plan['points'] if row['tick'] == a]
    local = control['local_player']
    player, wire = playback['follow_player'], local['pawn_wire_handle']
    io.require((a,b) == (151457,1519) and point['pawn'] == darkness['held']['pawn']
               and point['handle'] == darkness['held']['active_handle']
               and prior_ref == reference['matched_comparison'] and plan_ref == reference['source_plan']
               and control_ref == prior['control'] and playback_ref == prior['control_playback']
               and pin_demo(control['recorded_demo']['path']) == control['recorded_demo'] == playback['demo']
               and plan['candidate'] == reference['demo'] == pin_demo(reference['demo']['path'])
               and pin_demo(reference['source']['path']) == reference['source'],
               'Exact source, conversion, held pawn and genuine control required')
    verified = {row['actual_paused_console_label'] for row in playback['samples']
                if row['console_label_stable'] and row['observer_target_bracketed']
                and len(row['actors']) == 1 and row['actors'][0]['source_wire_handle'] == wire}
    io.require({b, other} <= verified and pin_map(reference['map']['path']) == reference['map'],
               'Both genuine tick witnesses and the installed map are required')
    args.out.mkdir()
    native_ref, native, candidate = capture_views(
        args.out/'candidate',
        ['--source-weapon-plan', plan_ref['path'], '--opening-tick', '0', '--seek-timescale', '.01',
         '--weapon-identity', '--paired-owner-inventory', '--probe-ticks', str(a)],
        {a: (point['player'], point['pawn_wire_handle'])}, {a: position}, slow_seek=True,
    )
    io.require(native['original_source_unchanged'] and native['source_plan_unchanged']
               and native['demo'] == reference['demo'], 'Exact independent conversion required')
    actual, candidate_frames = candidate[a]
    io.require(actual['actual'] == position, 'Original localized camera required')
    genuine_ref, genuine_native, genuine = capture_views(
        args.out/'genuine',
        ['--control-recording', control_ref['path'], '--follow-player', player,
         '--only-pawn', str(local['pawn_index']), '--ticks', str(b), str(other)],
        {b: (player, wire), other: (player, wire)}, {b: position, other: position},
    )
    io.require(genuine_native['demo'] == control['recorded_demo'] and
               all(genuine[t][0]['actual'] == position for t in (b, other))
               and pin_map(reference['map']['path']) == reference['map'],
               'Shared exact camera and unchanged installed map required')
    genuine_frames, other_frames = (genuine[t][1] for t in (b, other))
    measurement = dark_pixel_response(candidate_frames, genuine_frames, other_frames)
    comparisons = dict(candidate_genuine=compare(candidate_frames, genuine_frames),
                       candidate_other=compare(candidate_frames, other_frames),
                       genuine_repeat_view=compare(genuine_frames, other_frames))
    report = dict(schema='independent-nuke-dark-region-response.2000948.v1', producer=io.pin(__file__),
                  reference=reference_ref, candidate=native_ref, genuine=genuine_ref,
                  map=reference['map'], client_sha256=reference['client_sha256'], position=position,
                  candidate_tick=a, genuine_ticks=[b,other], focus=measurement,
                  comparisons=comparisons, frames_saved=0, promoted=False,
                  limitations=['The genuine camera is matched at two distinct labels.',
                               'Visible geometry and materials are not independently identified by this test.'])
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)


if __name__ == '__main__':
    main()
