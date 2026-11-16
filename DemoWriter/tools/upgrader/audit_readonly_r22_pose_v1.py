"""Join current native cached poses with original r22 active-weapon fields.

Reports the observed attachment transform and partial coverage without claiming
render submission, exact animation phase, source pose accuracy or seam limits.
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
import tempfile

from .current_capture_2000938 import destination_dockcase_v1 as io
from .audit_external_player_state_v1 import class_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('observation', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    observation_ref, observation = io.document(args.observation)
    io.require(observation['schema'] == 'owned-readonly-r22-poses.2000943.v1' and
               observation['state'] == 'observations_collected' and observation['owned_process_closed'] and
               observation['alias_removed'] and observation['source_unchanged'] and observation['runtime_unchanged'],
               'Closed successful owned observation required')
    io.require(io.pin(observation['demo']['path']) == observation['demo'], 'Observed candidate changed')
    boundary_ref, boundaries = io.document(observation['source_roster']['path'])
    io.require(boundary_ref == observation['source_roster'], 'Original roster changed')
    source = boundaries['source']; io.require(io.pin(source['path']) == source, 'Original r22 changed')
    writer = io.ROOT/'DemoWriter/target/release/demo-writer.exe'
    reader = io.ROOT/'DemoWriter/target/release/audit-entity-fields.exe'
    tools = [io.pin(writer), io.pin(reader)]
    raw = subprocess.check_output([str(writer), 'class-paths', '--class', 'CCSPlayerPawn', source['path']], timeout=120).decode()
    paths = {key: json.loads(value) for key, value in (line.split('\t', 1) for line in raw.splitlines())}
    path = paths['CCSPlayerPawn.CCSPlayer_WeaponServices.m_hActiveWeapon']
    cls = class_id(Path(source['path']).read_bytes(), 'CCSPlayerPawn')
    obligations = {}
    for sample in observation['samples']:
        io.require(sample['console_label_stable'], 'Console label changed during observed group')
        tick = sample['actual_paused_console_label']
        for actor in sample['actors']:
            key = (tick, actor['index'], actor['source_wire_handle'] >> 14)
            io.require(key not in obligations and actor['two_pass_equal'], 'Duplicate or transient actor sample')
            obligations[key] = actor
    io.require(obligations, 'Accepted native observations required')
    queries = [dict(tick=tick, entity_id=index, class_id=cls, serial=serial, field_paths=[path]) for tick, index, serial in obligations]
    with tempfile.TemporaryDirectory(prefix='readonly-pose-audit-', dir=io.SCRATCH) as temp:
        query = Path(temp)/'queries.json'
        query.write_text(json.dumps(dict(queries=queries)), encoding='utf8')
        raw = subprocess.check_output([str(reader), source['path'], str(query)], timeout=180)
    rows = json.loads(raw); lookup = {}
    for row in rows:
        key = (row['tick'], row['entity_id'], row['serial'])
        io.require(key not in lookup and row['field_path'] == path and row['value'].startswith('U32('),
                   'Complete typed generation-specific source field required')
        lookup[key] = int(row['value'][4:-1])
    io.require(set(lookup) == set(obligations), 'Complete source obligation coverage required')
    values = []
    for key, actor in obligations.items():
        pawn, weapon = actor['pawn'], actor['weapon']
        anchor = pawn['records'][pawn['names'].index('wpn')]
        root = weapon['records'][0]
        quaternion_dot = abs(sum(a*b for a,b in zip(anchor[4:8],root[4:8])))
        quaternion_dot /= math.sqrt(sum(x*x for x in anchor[4:8])*sum(x*x for x in root[4:8]))
        values.append(dict(tick=key[0], pawn=key[1], serial=key[2], pawn_model=pawn['model_name'],
                           weapon_model=weapon['model_name'], source_active_handle=lookup[key],
                           native_active_wire_handle=actor['active_weapon_wire_handle'],
                           active_handle_matches_source=lookup[key] == actor['active_weapon_wire_handle'],
                           weapon_root_to_pawn_wpn_distance=math.dist(anchor[:3],root[:3]),
                           weapon_root_to_pawn_wpn_angle_degrees=math.degrees(2*math.acos(min(1.,quaternion_dot))),
                           exact_root_record_match=anchor == root,
                           algorithm=actor['graph_fields']['m_nAnimationAlgorithm'],
                           recipe_version=actor['graph_fields']['m_nSerializePoseRecipeVersionAG2']))
    io.require(all(io.pin(ref['path']) == ref for ref in tools) and io.pin(args.observation) == observation_ref, 'Audit inputs changed')
    report = dict(schema='readonly-r22-pose-audit.v1', producer=io.pin(__file__), observation=observation_ref,
                  source=source, source_roster=boundary_ref, candidate=observation['demo'], tools=tools,
                  accepted_observations=len(values), refused_observations=sum(len(s['errors']) for s in observation['samples']),
                  active_weapon_mismatches=sum(not v['active_handle_matches_source'] for v in values),
                  max_weapon_root_distance=max(v['weapon_root_to_pawn_wpn_distance'] for v in values),
                  max_weapon_root_angle_degrees=max(v['weapon_root_to_pawn_wpn_angle_degrees'] for v in values),
                  exact_root_records=sum(v['exact_root_record_match'] for v in values), rows=values,
                  frames_saved=0, native_pose_accuracy_qualified=False, renderer_submission_qualified=False,
                  conversion_qualified=False,
                  limitations='Accepted cached observations at two paused labels only. Refused actors remain unproven. Source weapon identity is checked; correct rendered meshes, grip geometry, native phase, original pose accuracy and seams are not established.')
    args.out.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps({key:report[key] for key in ('accepted_observations','refused_observations','active_weapon_mismatches','max_weapon_root_distance','max_weapon_root_angle_degrees','exact_root_records')}))
    return 0 if not report['active_weapon_mismatches'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
