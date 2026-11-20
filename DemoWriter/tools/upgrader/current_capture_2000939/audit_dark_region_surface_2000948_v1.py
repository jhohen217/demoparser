"""Associate sparse dark-region pixel measurements with installed Nuke geometry."""

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..numeric_evidence_destination_2000947_v1 import pin as pin_large
from ..numeric_report_io_v1 import document
from ..raycast_nuke_surface_v1 import trace
from .capture_fixed_camera_source_plan_2000948_v1 import capture_views
from .readonly_fixed_camera_lighting_2000948_v2 import stable_pixels
from .readonly_indirect_window_2000948_v1 import THRESHOLD


def sparse_pixels(mask, cell_size=24):
    """Select one representative from each occupied pixel cell."""
    yy, xx = np.nonzero(mask)
    cells = {}
    for x, y in zip(xx.tolist(),yy.tolist(),strict=True):
        cells.setdefault((x//cell_size,y//cell_size),[]).append((x,y))
    witnesses = []
    for (i,j), points in sorted(cells.items()):
        center = ((i+.5)*cell_size, (j+.5)*cell_size)
        witnesses.append(min(points,key=lambda p: (p[0]-center[0])**2+(p[1]-center[1])**2))
    return witnesses


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference','geometry','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source, study = document(args.reference)
    io.require(study['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1',
               'Pinned independent dark region required')
    geometry = pin_large(args.geometry.absolute())
    match_ref, match = document(study['matched_comparison']['path'])
    plan_ref, plan = document(study['source_plan']['path'])
    control_ref, control = document(match['control']['path'])
    playback_ref, playback = document(match['control_playback']['path'])
    region = study['largest_dark_region']
    a, b, position = region['candidate_tick'], region['genuine_tick'], region['camera']
    point, = [p for p in plan['points'] if p['tick'] == a]
    local, player = control['local_player'], playback['follow_player']
    io.require(match_ref == study['matched_comparison'] and plan_ref == study['source_plan']
               and control_ref == match['control'] and playback_ref == match['control_playback']
               and plan['candidate'] == study['demo'] and (a,b) == (151457,1519)
               and pin_large(study['map']['path']) == study['map'], 'Exact localized inputs required')
    args.out.mkdir()
    a_ref, converted, a_views = capture_views(
        args.out/'candidate',
        ['--source-weapon-plan', plan_ref['path'], '--opening-tick', '0', '--seek-timescale', '.01',
         '--paired-owner-inventory', '--weapon-identity', '--probe-ticks', str(a)],
        {a:(point['player'],point['pawn_wire_handle'])}, {a:position}, slow_seek=True,
    )
    b_ref, genuine, b_views = capture_views(
        args.out/'genuine',
        ['--control-recording', control_ref['path'], '--follow-player', player,
         '--only-pawn', str(local['pawn_index']), '--ticks', str(b)],
        {b:(player,local['pawn_wire_handle'])}, {b:position},
    )
    io.require(converted['demo'] == study['demo'] and genuine['demo'] == control['recorded_demo']
               and a_views[a][0]['actual'] == position == b_views[b][0]['actual']
               and converted['original_source_unchanged'] and converted['source_plan_unchanged'],
               'Exact camera and demo identity required')
    left, right = a_views[a][1], b_views[b][1]
    mask = (stable_pixels(left) & stable_pixels(right) & (left[0].max(axis=2)<THRESHOLD)
            & (right[0].max(axis=2)>=32))
    pixels = sparse_pixels(mask)
    io.require(0 < len(pixels) <= 64, 'One localized dark pixel cluster required')
    rays = {}
    for fov in (85,90,95):
        hits = trace(args.geometry, position, pixels, fov)
        rays[str(fov)] = dict(rows=hits, nearest_counts=Counter(
            row['hits'][0]['node'] if row['hits'] else '<none>' for row in hits))
        print(f'{fov} degree field of view: {rays[str(fov)]["nearest_counts"]}',flush=True)
    io.require(pin_large(args.geometry.absolute()) == geometry
               and pin_large(study['map']['path']) == study['map'], 'Geometry or map changed')
    report = dict(schema='independent-nuke-dark-region-world-rays.2000948.v1', producer=io.pin(__file__),
                  reference=source, geometry=geometry, map=study['map'], position=position,
                  candidate=a_ref, genuine=b_ref, dark_pixels=int(mask.sum()), sparse_pixels=pixels,
                  rays=rays, frames_saved=0,
                  limitations=['The rays use three assumed 4:3 horizontal fields of view.',
                               'The exported map can include invisible surfaces and omit dynamic occluders.',
                               'Nearest CPU ray hits are surface candidates without a native object-ID buffer.'])
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(io.pin(path),flush=True)


if __name__ == '__main__':
    main()
