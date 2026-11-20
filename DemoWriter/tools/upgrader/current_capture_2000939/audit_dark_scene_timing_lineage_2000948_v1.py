"""Localize the dark-region difference before and after weapon timing."""

import argparse
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .capture_fixed_camera_source_plan_2000948_v1 import capture_views
from .readonly_fixed_camera_lighting_2000948_v2 import shared_edges, stable_pixels
from .readonly_indirect_window_2000948_v1 import THRESHOLD
from .readonly_viewmodel_window_2000948_v1 import difference


def measure_timing_lineage(base, timed, genuine):
    stable = stable_pixels(base) & stable_pixels(timed) & stable_pixels(genuine)
    actual, successor, control = base[0], timed[0], genuine[0]
    bright = control.max(axis=2) >= 32
    dark_base = stable & bright & (actual.max(axis=2) < THRESHOLD)
    dark_timed = stable & bright & (successor.max(axis=2) < THRESHOLD)
    changes = difference(actual,successor) > THRESHOLD
    return dict(stable_pixels=int(stable.sum()), dark_base=int(dark_base.sum()),
                dark_timed=int(dark_timed.sum()), dark_both=int((dark_base & dark_timed).sum()),
                dark_base_only=int((dark_base & ~dark_timed).sum()),
                dark_timed_only=int((dark_timed & ~dark_base).sum()),
                base_to_timed_changed=int((stable & changes).sum()),
                dark_union_changed=int(((dark_base | dark_timed) & changes).sum()),
                base_to_timed_edges=shared_edges(actual,successor,stable),
                base_to_genuine_edges=shared_edges(actual,control,stable),
                timed_to_genuine_edges=shared_edges(successor,control,stable))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference','timing-receipt','base-plan','out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source_ref, study = document(args.reference)
    timing_ref, lineage = document(args.timing_receipt)
    base_ref, base = document(args.base_plan)
    timed_ref, timed = document(study['source_plan']['path'])
    pair_ref, pair = document(study['matched_comparison']['path'])
    control_ref, control = document(pair['control']['path'])
    playback_ref, playback = document(pair['control_playback']['path'])
    dark = study['largest_dark_region']
    a,b,position = dark['candidate_tick'],dark['genuine_tick'],dark['camera']
    base_point, = [p for p in base['points'] if p['tick'] == a]
    timed_point, = [p for p in timed['points'] if p['tick'] == a]
    local = control['local_player']
    player = playback['follow_player']
    io.require(study['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1'
               and lineage['schema'] == 'source-built-timing-timeline-pilot.v1'
               and lineage['base'] == base['candidate'] and lineage['output'] == timed['candidate'] == study['demo']
               and lineage['source'] == base['source'] == timed['source'] == study['source']
               and base_point == timed_point and (a,b) == (151457,1519)
               and timed_ref == study['source_plan'] and pair_ref == study['matched_comparison']
               and control_ref == pair['control'] and playback_ref == pair['control_playback']
               and pin_map(study['map']['path']) == study['map'],
               'Exact same-source timing ancestry and camera required')
    args.out.mkdir()
    observations = {}
    frames = {}
    for role, plan_ref, plan in [('base',base_ref,base),('timed',timed_ref,timed)]:
        native_ref, data, views = capture_views(
            args.out/role,
            ['--source-weapon-plan',plan_ref['path'],'--opening-tick','0','--seek-timescale','.01',
             '--weapon-identity','--paired-owner-inventory','--probe-ticks',str(a)],
            {a:(base_point['player'],base_point['pawn_wire_handle'])}, {a:position}, slow_seek=True)
        io.require(data['demo'] == plan['candidate'] and data['original_source_unchanged']
                   and data['source_plan_unchanged'] and views[a][0]['actual'] == position,
                   'Exact source-planned successor observation required')
        actor, = data['samples'][0]['actors']
        io.require(actor['active_weapon_wire_handle'] == base_point['handle'],
                   'Same source-held weapon required')
        observations[role] = dict(native=native_ref,demo=data['demo'],label=a)
        frames[role] = views[a][1]
    genuine_ref, genuine, genuine_views = capture_views(
        args.out/'genuine',
        ['--control-recording',control_ref['path'],'--follow-player',player,'--only-pawn',
         str(local['pawn_index']),'--ticks',str(b)],
        {b:(player,local['pawn_wire_handle'])}, {b:position})
    io.require(genuine['demo'] == control['recorded_demo'] and genuine_views[b][0]['actual'] == position
               and pin_map(study['map']['path']) == study['map'], 'Exact genuine camera and map required')
    observations['genuine'] = dict(native=genuine_ref,demo=genuine['demo'],label=b)
    result = dict(schema='independent-nuke-dark-scene-timing-lineage.2000948.v1', producer=io.pin(__file__),
                  localization=source_ref,timing=timing_ref,base_plan=base_ref,timed_plan=timed_ref,
                  camera=position,held=base_point,observations=observations,frames_saved=0,
                  measurement=measure_timing_lineage(frames['base'],frames['timed'],genuine_views[b][1]))
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(io.pin(path),flush=True)


if __name__ == '__main__':
    main()
