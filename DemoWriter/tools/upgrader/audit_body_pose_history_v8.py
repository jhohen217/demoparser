"""Cold-check observed pose snapshots and source ticks without fitting a clock.

This binds stored history, interpolation output and scene input only. It does
not select the native interpolation mode/time or qualify body-source accuracy.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.readonly_body_pose_history_2000947_v3 import layout, records
from .demo_file_io_v1 import pin_demo
from .capture_source_roles_v2 import load as load_source_roles
from .numeric_report_io_v2 import document
from .audit_running_pose_components_v3 import packet_server_clock
from .external_cs2_upgrader_v1 import wire
from .readonly_pose_metrics_v1 import unit, conjugate, rotate, multiply, angle
from .replay_body_pose_history_2000947_v1 import replay
from .native_rig_metadata_v1 import load as load_rigs, check as check_rig


def verify_snapshot(snapshot, value, bones):
    io.require(snapshot['value_hex'] == value.hex(), 'Exact retained native pose descriptor required')
    resource, data = struct.unpack_from('<QQ', value)
    io.require(snapshot['available'] == bool(data), 'Exact pose buffer availability required')
    if not data:
        return None
    raw = bytes.fromhex(snapshot['transforms_hex'])
    io.require(len(raw) == bones*32 and snapshot['resource'] == resource and snapshot['data'] == data and
               all(math.isfinite(v) for v in struct.unpack('<'+'f'*(bones*8), raw)) and
               hashlib.sha256(raw).hexdigest().upper() == snapshot['transform_sha256'],
               'Complete finite native transforms and checksum required')
    return raw


def local_physical_errors(actor):
    h = actor['graph_fields']['_observed_body_pose_history']
    local = list(struct.iter_unpack('<8f', bytes.fromhex(h['working']['transforms_hex'])))
    rig = actor['pawn']
    io.require(len(local) == len(rig['records']) == len(rig['parents']) == len(rig['names']),
               'Complete paused rig and local poses required')
    errors = []
    for i, parent in enumerate(rig['parents']):
        if parent < 0:
            continue
        io.require(parent < len(local), 'Bounded native bone parent required')
        a, b = rig['records'][i], rig['records'][parent]
        inverse = conjugate(unit(b[4:8]))
        delta = rotate(inverse, [a[k]-b[k] for k in range(3)])
        errors.append(dict(bone=rig['names'][i], parent=rig['names'][parent],
            translation_error=math.dist(delta, local[i][:3]),
            rotation_error_degrees=angle(multiply(inverse, unit(a[4:8])), local[i][4:8])))
    return dict(all_child_bones=errors, maximum_translation_error=max(r['translation_error'] for r in errors),
                maximum_rotation_error_degrees=max(r['rotation_error_degrees'] for r in errors),
                physical_parent_basis_is_observed=True, complete_physical_pose_reproduction_qualified=False)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--observation', type=Path, required=True)
    p.add_argument('--recipe-epochs', type=Path, required=True)
    p.add_argument('--components', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--plan', type=Path, required=True)
    p.add_argument('--rig-metadata', type=Path)
    p.add_argument('--source-motion-audit', type=Path)
    args = p.parse_args(argv)
    dr, design = io.document(args.plan)
    io.require(design['schema'] == 'combined-body-eye-phase-diagnostic-plan.2000947.v1', 'Exact combined diagnostic plan required')
    design = dict(design, replay_model=design['body_replay'], native_profile=design['body_profile'])
    io.require(design['replay_model'] == io.pin(Path(replay.__code__.co_filename)), 'Exact pre-sealed replay model required')
    nr, native = document(args.observation)
    source_roles = load_source_roles(nr, native, design, args.source_motion_audit)
    io.require(native['process_birth_filetime'] > 116444736000000000+args.plan.stat().st_mtime_ns//100 and
               native['demo'] == design['source'] and
               [w['requested_tick'] for w in native['running_windows']] == [w['start'] for w in design['windows']],
               'Fresh post-seal native process and complete selected windows required')
    er, epochs = document(args.recipe_epochs)
    cr, component = document(args.components)
    io.require(native['state'] == 'observations_collected' and not native['failures'] and
               native['owned_process_closed'] and native['process_exit_code'] == 0 and
               all(native[k] for k in ('source_unchanged','runtime_unchanged','adapter_sources_unchanged',
                   'alias_removed','fps_limit_controls_restored','demo_prediction_control_restored')),
               'Closed restored successful native observations required')
    io.require(all(io.pin(x['path']) == x for x in native['adapter_sources']) and
               source_roles['native_demo'] == native['demo'] and pin_demo(native['demo']['path']) == native['demo'],
               'Unchanged capture sources and original genuine recording required')
    rows = [r for w in native['running_windows'] for r in w['rows']]
    io.require(rows and epochs['observation'] == component['observation'] == nr and component['recipe_epochs'] == er and
               len(rows) == len(epochs['rows']) == component['accepted_frames'] == component['matching_frames'] and
               component['mismatching_frames'] == 0 and epochs['unambiguous_resident_identity_frames'] == len(rows),
               'All raw rows, exact resident recipes and matching typed components required')
    pr, profile = io.document(Path(__file__).parent/'profiles/body_pose_history_2000947_v1.json')
    io.require(pr['sha256'] == '6C726110EBA29F16DC012835B08624F83E3C618025D126B116037E8C9AD47559',
               'Exact native snapshot callbacks and history type required')
    data = Path(native['demo']['path']).read_bytes()
    labels = sorted({f[2] for f in wire.frames(data) if f[1] & ~64 in (7,13) and f[2] >= 2})
    clock = packet_server_clock(data, labels)
    cpr, clock_profile = io.document(Path(design['native_profile']['path']))
    io.require(cpr == design['native_profile'] and clock_profile['original_profile'] == pr, 'Exact native clock/pose profile pairing required')
    metadata = {a['pawn']['bone_order_sha256']:a['pawn'] for s in native['samples'] for a in s['actors']}
    rig_ref = None
    if args.rig_metadata is not None:
        rig_ref, supplied = load_rigs(args.rig_metadata)
        metadata.update(supplied)
    for row in rows:
        rig = row['graph_fields']['_observed_body_pose_history']['physical_rig_metadata']
        check_rig(rig)
        metadata[rig['bone_order_sha256']] = rig
    checked = []
    replay_checks = []
    physical_checks = []
    tick_matches = 0
    used_ticks = set()
    changed = collections.Counter()
    for row, recipe in zip(rows, epochs['rows']):
        io.require(row['demo_label'] == recipe['demo_label'] and row['client_tick'] == recipe['client_tick'],
                   'Exact native row and recipe pairing required')
        h = row['graph_fields']['_observed_body_pose_history']
        header = bytes.fromhex(h['header_hex'])
        io.require(h['profile'] == pr and h['two_pass_equal'] and h['interpolation_mode_observed'] and h['body_and_eye_observed_in_same_recipe_pose_bracket'] and
                   h['maximum_history_transform_buffers_per_mode'] == 2 and len(header) == 0x48,
                   'Exact bounded paired history diagnostic required')
        base = struct.unpack_from('<Q', header)[0]-profile['vtable']
        io.require(struct.unpack_from('<Q', header, 0x30)[0] == base+profile['snapshot_source_callback'] and
                   struct.unpack_from('<Q', header, 0x40)[0] == base+profile['snapshot_apply_callback'],
                   'Exact retained virtual dispatch and callbacks required')
        argument = h['call_argument_observation']
        io.require(argument['profile'] == cpr and argument['delay_bypass_argument'] == 0, 'Exact bound native interpolation arguments required')
        scene = struct.unpack_from('<Q', header, profile['snapshot_source_callback_in_interpolator'])[0]
        source_scene, source_method, apply_scene, apply_method = struct.unpack_from('<4Q', header, 0x28)
        io.require(source_scene == apply_scene == scene and apply_method-source_method ==
                   profile['snapshot_apply_callback']-profile['snapshot_source_callback'],
                   'Same-scene observed snapshot source/apply pair required')
        bones = h['bone_count']
        cached = verify_snapshot(h['cached_output'], bytes.fromhex(h['cached_output']['value_hex']), bones)
        scene_input = verify_snapshot(h['scene_input'], bytes.fromhex(h['scene_input']['value_hex']), bones)
        working = verify_snapshot(h['working'], bytes.fromhex(h['working']['value_hex']), bones)
        io.require(cached is not None and cached == scene_input and h['cache_equals_scene_input'],
                   'Actual interpolation output must match every scene-input transform')
        differences = tuple(i for i in range(bones) if working[i*32:(i+1)*32] != scene_input[i*32:(i+1)*32])
        changed[differences] += 1
        prediction = replay(h)
        if 'predicted_hex' in prediction:
            predicted = bytes.fromhex(prediction.pop('predicted_hex'))
            io.require(len(predicted) == len(cached), 'Every body transform must be predicted')
            expected_values = list(struct.unpack('<'+'f'*(len(predicted)//4), predicted))
            native_values = list(struct.unpack('<'+'f'*(len(cached)//4), cached))
            prediction.update(predicted_sha256=hashlib.sha256(predicted).hexdigest().upper(),
                native_sha256=h['cached_output']['transform_sha256'], exact=predicted == cached,
                wrong_bits=sum((a^b).bit_count() for a,b in zip(predicted,cached)),
                maximum_component_error=max(abs(a-b) for a,b in zip(expected_values,native_values)))
        replay_checks.append(dict(label=row['demo_label'], client_tick=row['client_tick'], **prediction))
        rig = metadata[h['physical_bone_order_sha256']]
        io.require(rig['model_name'] == row['pawn_model'], 'Exact native rig model identity required')
        io.require(row['bone_order_sha256'] == h['physical_bone_order_sha256'], 'Same physical bone order required')
        actor = dict(graph_fields=row['graph_fields'], pawn=dict(names=rig['names'], parents=rig['parents'],
            records=list(struct.iter_unpack('<8f',bytes.fromhex(h['physical_transforms_hex'])))))
        physical = local_physical_errors(actor)
        physical_checks.append(dict(label=row['demo_label'], client_tick=row['client_tick'], **physical))
        modes = []
        for context in h['histories']:
            info = layout(bytes.fromhex(context['header_hex']))
            io.require(info == context['layout'] and info['count'] == len(context['entries']) and
                       context['transform_buffers_observed'] == min(2, info['count']), 'Complete retained ring header/order required')
            points = []
            for j, point in enumerate(context['entries']):
                physical = info['head']+j
                if physical >= info['capacity']:
                    physical -= info['capacity']
                tick, slot = struct.unpack_from('<ih', bytes.fromhex(point['record_hex']))
                io.require(j == point['logical_index'] and physical == point['physical_index'] and
                           tick == point['tick'] and slot == point['value_slot'] and 0 <= slot < info['capacity'],
                           'Exact active native record and slot indirection required')
                packet = clock.get(tick)
                io.require(packet is not None, 'Native pose-history timestamp absent from original explicit server clock')
                used_ticks.add(tick)
                tick_matches += 1
                snapshot = point['snapshot']
                if j < 2:
                    verify_snapshot(snapshot, bytes.fromhex(point['value_hex']), bones)
                else:
                    io.require(not snapshot['available'] and snapshot['reason'] ==
                        'transform_buffer_not_sampled_in_bounded_diagnostic', 'Unsampled transforms must remain explicit')
                points.append(dict(tick=tick, packet_label=packet, value_slot=slot,
                                   epoch=bytes.fromhex(point['value_hex'])[profile['epoch_in_value']],
                                   transform_observed=j < 2, source_clock_offset=0))
            modes.append(dict(mode=context['mode'], delay=info['delay_seconds'], entries=points))
        checked.append(dict(label=row['demo_label'], client_tick=row['client_tick'],
                            cache_equals_scene_input=True, working_input_changed_indices=list(differences), histories=modes))
    paused = [dict(label=s['actual_paused_console_label'], **local_physical_errors(a))
              for s in native['samples'] for a in s['actors']]
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase pose history audit required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    summary = dict(rows=len(rows), cache_scene_input_exact=len(rows), active_history_source_tick_matches=tick_matches,
        working_input_differences=[dict(indices=list(k), rows=v) for k,v in changed.items()],
        paused_physical_pose_comparisons=len(paused),
        maximum_paused_child_translation_error=max((v['maximum_translation_error'] for v in paused), default=None),
        maximum_paused_child_rotation_error_degrees=max((v['maximum_rotation_error_degrees'] for v in paused), default=None))
    summary.update(replay_classifications=dict(collections.Counter(r['classification'] for r in replay_checks)),
        bit_exact_replay_rows=sum(r.get('exact',False) for r in replay_checks),
        supported_replay_rows=sum('maximum_component_error' in r for r in replay_checks),
        maximum_replay_component_error=max((r.get('maximum_component_error',0) for r in replay_checks),default=None),
        maximum_running_child_translation_error=max(r['maximum_translation_error'] for r in physical_checks),
        maximum_running_child_rotation_error_degrees=max(r['maximum_rotation_error_degrees'] for r in physical_checks))
    result = dict(schema='body-pose-history-audit.2000947.v3', producer=io.pin(__file__), observation=nr,
                  recipe_epochs=er, components=cr, native_profile=pr, source=native['demo'], source_roles=source_roles,
                  source_packet_clock={tick:clock[tick] for tick in sorted(used_ticks)}, summary=summary,
                  rows=checked, paused_physical_pose_comparisons=paused,
                  plan=dr, rig_metadata=rig_ref, paused_actor_errors=[s['errors'] for s in native['samples']], replay_model=design['replay_model'], native_clock_profile=cpr, replay_checks=replay_checks,
                  running_physical_pose_comparisons=physical_checks,
                  all_observed_pose_replay_bit_exact=all(r.get('exact',False) for r in replay_checks),
                  active_headers_and_selected_transform_buffers_verified=True,
                  full_history_transform_buffers_observed=False, actual_interpolation_mode_time_bound=True,
                  stored_argument_is_completion_fence=False,
                  full_physical_pose_reproduction_qualified=False, source_body_pose_accuracy_qualified=False,
                  seam_gate_qualified=False, conversion_qualified=False, promoted=False)
    io.require(io.pin(args.observation) == nr and io.pin(args.recipe_epochs) == er and io.pin(args.components) == cr,
               'Pose history audit parents changed')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=summary)))


if __name__ == '__main__':
    main()
