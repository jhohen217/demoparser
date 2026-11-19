"""Check exact paused clocks, typed source state and base pose-array bindings.

This is a base-reader control, not a seam, native history or original-pose
accuracy gate. No bone values are used to choose expected source state.
"""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import uuid

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .numeric_report_io_v2 import document
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import resident_path
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire


def closed_samples(native, plan):
    io.require(native['schema'] == 'owned-readonly-genuine-control-playback.2000947.v1' and
               native['state'] == 'observations_collected' and not native['failures'] and
               native['process_exit_code'] == 0 and native['recording_provenance']['kind'] == 'genuine' and
               all(native[name] for name in ('owned_process_closed', 'source_unchanged', 'runtime_unchanged',
                   'adapter_sources_unchanged', 'alias_removed', 'fps_limit_controls_restored')) and
               [row['requested_tick'] for row in native['samples']] == plan['ticks'], 'Complete restored genuine control required')
    samples = []
    for sample in native['samples']:
        tick = sample['requested_tick']
        io.require(not sample['scene_errors'] and not sample['errors'] and len(sample['actors']) == 1 and
            len(sample['scene_metadata']) == 1 and sample['console_label_stable'] and sample['observer_target_bracketed'] and
            sample['actual_paused_console_label'] == sample['demo_player_before']['normalized_tick_readonly_candidate'] ==
            sample['demo_player_after']['normalized_tick_readonly_candidate'] == tick, 'Exact paused console/provider labels required')
        actor, scene = sample['actors'][0], sample['scene_metadata'][0]
        io.require(actor['two_pass_equal'] and scene['two_pass_equal'], 'Complete paired pose/scene reads required')
        for role in ('pawn', 'weapon'):
            pose, model = actor[role], scene[role]
            io.require(pose['model_name'] == model['model_name'] and model['resource_binding_present'] and
                pose['bone_count'] == model['model_bone_count'] == model['cached_bone_count'] ==
                len(pose['records']) == len(pose['names']) == len(pose['parents']) and pose['bone_count'] > 0 and
                all(len(row) == 8 and all(math.isfinite(value) for value in row) for row in pose['records']),
                'Complete finite bound model/pose arrays required')
        samples.append((tick, actor))
    return samples


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--observation', type=Path, required=True)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(), 'Fresh Dockcase output required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    nr, native = document(args.observation)
    pr, plan = io.document(args.plan)
    io.require(native['source_roster'] == plan['source_control'] and
               all(io.pin(ref['path']) == ref for ref in plan['producers_and_static_proofs']), 'Pre-run plan/source unchanged')
    samples = closed_samples(native, plan)
    source = pin_demo(native['demo']['path'])
    io.require(source == native['demo'], 'Original genuine DEM changed')
    ts = Toolset()
    data = Path(source['path']).read_bytes()
    cid = class_id(data, 'CCSPlayerPawn')
    checkpoints = {frame[2] for frame in wire.frames(data) if frame[1] & ~64 == 13}
    def query_fields(queries):
        query = io.SCRATCH/('basic-pose-source-query-'+uuid.uuid4().hex+'.json')
        try:
            with query.open('x', encoding='utf8') as stream:
                json.dump(dict(queries=queries), stream)
            raw = subprocess.check_output([str(ts.tool('audit-entity-fields')), source['path'], str(query)], timeout=120)
            io.require(len(raw) <= 2*1024**2, 'Bounded original source query required')
            return reconcile(json.loads(raw), checkpoints)[0]
        finally:
            if query.exists():
                os.unlink(query)
    first_tick, first_actor = samples[0]
    catalog = query_fields([dict(tick=first_tick, entity_id=first_actor['index'], serial=first_actor['source_wire_handle'] >> 14,
                          class_id=cid, field_paths=[])])
    fields = ('m_iHealth', 'CCSPlayer_WeaponServices.m_hActiveWeapon')
    chosen = {name: list(resident_path(catalog, name)) for name in fields}
    queries = [dict(tick=tick, entity_id=actor['index'], serial=actor['source_wire_handle'] >> 14,
                    class_id=cid, field_paths=list(chosen.values())) for tick, actor in samples]
    values = query_fields(queries)
    keyed = {}
    for value in values:
        key = (value['tick'], value['entity_id'], value['serial'], tuple(value['field_path']))
        io.require(key not in keyed, 'Duplicate typed source query result')
        keyed[key] = value['value']
    io.require(len(keyed) == len(samples)*len(fields), 'Complete original source state required')
    rows = []
    for tick, actor in samples:
        expected = {name: keyed[tick, actor['index'], actor['source_wire_handle'] >> 14, tuple(path)] for name, path in chosen.items()}
        io.require(expected['m_iHealth'] == f"I32({actor['health']})" and
            expected['CCSPlayer_WeaponServices.m_hActiveWeapon'] == f"U32({actor['active_weapon_wire_handle']})",
            'Original typed health/held identity differs from native observation')
        rows.append(dict(tick=tick, pawn=actor['index'], wire_handle=actor['source_wire_handle'], source_values=expected,
            exact_provider_console_clock=True, source_state_matches=True,
            models={role: dict(name=actor[role]['model_name'], bones=actor[role]['bone_count']) for role in ('pawn', 'weapon')}))
    ts.check_unchanged()
    io.require(pin_demo(source['path']) == source and io.pin(nr['path']) == nr, 'Inputs changed during source audit')
    result = dict(schema='basic-pose-native-control-audit.2000947.v1', producer=io.pin(__file__), observation=nr,
        plan=pr, source=source, tools=ts.receipt(), rows=rows, accepted_paused_labels=len(rows),
        source_state_comparisons=len(keyed), missing_or_mismatched_source_fields=0,
        native_history_qualified=False, seams_qualified=False, source_pose_accuracy_qualified=False,
        conversion_qualified=False, promoted=False,
        limitations='Two paused model/pose, exact-clock and typed-source controls only. No rendering, grips, '
                     'prediction/history reconstruction, full animation or converter qualification.')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), accepted_labels=len(rows), source_state_comparisons=len(keyed))))


if __name__ == '__main__':
    main()
