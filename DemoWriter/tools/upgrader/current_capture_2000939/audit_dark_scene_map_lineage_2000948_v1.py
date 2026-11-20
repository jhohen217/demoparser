"""Compare the raw external output and retained conversion stages at one Nuke camera."""

import argparse
import json
from pathlib import Path

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..dockcase_output_path_v1 import fresh_directory
from ..numeric_evidence_destination_2000947_v1 import pin as pin_map
from ..numeric_report_io_v1 import document
from .audit_dark_scene_timing_lineage_2000948_v1 import measure_timing_lineage
from .capture_fixed_camera_source_plan_2000948_v1 import capture_views


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('reference', 'external-receipt', 'map-plan', 'checked-plan', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--raw-plan', type=Path)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    scene_ref, scene = document(args.reference)
    external_ref, external = document(args.external_receipt)
    map_ref, mapped = document(args.map_plan)
    checked_ref, checked = document(args.checked_plan)
    comparison_ref, comparison = document(scene['matched_comparison']['path'])
    control_ref, control = document(comparison['control']['path'])
    playback_ref, playback = document(comparison['control_playback']['path'])
    camera = scene['largest_dark_region']
    a,b,position = camera['candidate_tick'],camera['genuine_tick'],camera['camera']
    point, = [p for p in checked['points'] if p['tick'] == a]
    local,player = control['local_player'],playback['follow_player']
    io.require(scene['schema'] == 'independent-nuke-scene-lighting-verification.2000948.v1'
               and external['schema'] == 'external-cs2-upgrade.v1'
               and external['source'] == scene['source'] == mapped['source'] == checked['source']
               and external['output'] == mapped['candidate'] and (a,b) == (151457,1519)
               and comparison_ref == scene['matched_comparison'] and control_ref == comparison['control']
               and playback_ref == comparison['control_playback']
               and pin_map(scene['map']['path']) == scene['map'], 'Exact conversion ancestry required')
    roles = [('map_repaired',map_ref,mapped),('checked',checked_ref,checked)]
    if args.raw_plan:
        plan_ref, raw_plan = document(args.raw_plan)
        checked_raw_ref, verified = document(raw_plan['raw_render_probe_admission']['path'])
        raw_ref, raw = document(verified['raw']['path'])
        io.require(raw_ref == verified['raw'] and raw['receipt'] == external_ref
                   and raw['byte_exact'] and raw['source'] == external['source']
                   and raw['output'] == raw_plan['candidate'] == verified['demo']
                   and raw['output']['sha256'] == external['converter_output']['sha256']
                   and checked_raw_ref == raw_plan['raw_render_probe_admission']
                   and verified['point'] == point and verified['source_held_fields_verified']
                   and verified['structurally_valid'], 'Exact raw external observation required')
        roles.insert(0,('raw_external',plan_ref,raw_plan))
    args.out.mkdir()
    runs = {}
    frames = {}
    for role,ref,plan in roles:
        role_point, = [p for p in plan['points'] if p['tick'] == a]
        io.require(role_point == point, f'Equivalent held state required for {role}')
        nref,native,views = capture_views(
            args.out/role,
            ['--source-weapon-plan',ref['path'],'--opening-tick','0','--seek-timescale','.01',
             '--weapon-identity','--paired-owner-inventory','--probe-ticks',str(a)],
            {a:(point['player'],point['pawn_wire_handle'])},{a:position},slow_seek=True)
        io.require(native['demo'] == plan['candidate'] and native['original_source_unchanged']
                   and native['source_plan_unchanged'] and views[a][0]['actual'] == position,
                   'Exact source-planned paused view required')
        actor, = native['samples'][0]['actors']
        io.require(actor['active_weapon_wire_handle'] == point['handle'],
                   'Same exact source-held weapon required')
        runs[role] = dict(native=nref,demo=native['demo'],label=a,plan=ref)
        frames[role] = views[a][1]
    genuine_ref,genuine,genuine_views = capture_views(
        args.out/'genuine',
        ['--control-recording',control_ref['path'],'--follow-player',player,'--only-pawn',
         str(local['pawn_index']),'--ticks',str(b)],
        {b:(player,local['pawn_wire_handle'])},{b:position})
    io.require(genuine['demo'] == control['recorded_demo'] and genuine_views[b][0]['actual'] == position
               and pin_map(scene['map']['path']) == scene['map'], 'Exact genuine scene and unchanged map required')
    runs['genuine'] = dict(native=genuine_ref,demo=genuine['demo'],label=b)
    differences = []
    for parent,successor in zip(roles,roles[1:]):
        earlier,later = parent[0],successor[0]
        differences.append(dict(earlier=earlier,later=later,
            measurement=measure_timing_lineage(frames[earlier],frames[later],genuine_views[b][1])))
    report = dict(schema='independent-nuke-dark-scene-map-lineage.2000948.v1',producer=io.pin(__file__),
                  reference=scene_ref,external=external_ref,camera=position,held=point,runs=runs,
                  comparisons=differences,frames_saved=0)
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(io.pin(path),flush=True)


if __name__ == '__main__':
    main()
