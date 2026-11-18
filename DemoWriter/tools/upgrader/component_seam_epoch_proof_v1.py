"""Bind every seam sample to separate recipe and typed live-component epochs.

These checks establish packet provenance and held identity only. They do not
turn simulation time or the observer clock into a bone evaluation timestamp.
"""
import hashlib
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .partition_native_observation_v1 import verify as verify_projection
from .qualify_component_identity_epoch_v2 import normal_preroll, precise_tick
from .current_capture_2000939.qualify_simulation_primitive_types_2000946_v1 import validate_types


def bind_rows(native, epochs, states, proof_ref):
    rows = [r for w in native['running_windows'] for r in w['rows']]
    io.require(rows and len(rows) == len(epochs['rows']) == len(states['rows']) ==
               epochs['accepted_frames'] == states['accepted_frames'],
               'Every accepted recipe/component sample must be retained')
    io.require(states['mismatching_frames'] == 0 and states['matching_frames'] == len(rows)
               and not epochs['offset_fitted'] and not states['offset_fitted'],
               'Zero component mismatches and no fitted offsets required')
    result = []
    for raw, epoch, state in zip(rows, epochs['rows'], states['rows']):
        wire = raw['graph_fields']['_observed_recipe_wire']
        data = bytes.fromhex(wire['data_hex'])
        binding = raw['graph_fields']['_simulation_time_primitive']
        info = raw['graph_fields']['_component_epoch_candidates']
        io.require(wire['full_recipe_and_pose_bracket_equal'] and len(data) == wire['bytes']
                   and hashlib.sha256(data).hexdigest().upper() == wire['sha256'] == epoch['native_data_sha256']
                   and wire['version'] == epoch['native_version']
                   and wire['active_slot'] == epoch['native_active_slot'],
                   'Complete exact native recipe identity required')
        io.require(binding['proof'] == proof_ref and binding['primitive_representation_qualified']
                   and binding['type_name'] == 'float32' and binding['read_width_bytes'] == 4
                   and info['full_outer_bracket_equal'], 'Coherent loaded float32 binding required')
        io.require(raw['demo_label'] == epoch['demo_label'] == state['demo_label']
                   and raw['client_tick'] == epoch['client_tick']
                   and epoch['matched_packet_labels'] == [raw['demo_label']]
                   and len(epoch['matched_packet_server_ticks']) == 1
                   and epoch['offset_applied'] == 0
                   and state['recipe_packet_label'] == raw['demo_label']
                   and state['recipe_packet_server_tick'] == epoch['matched_packet_server_ticks'][0],
                   'Unchanged exact recipe packet labels required')
        pt = precise_tick(info['fields']['pawn']['m_flSimulationTime'], states['declared_server_interval'])
        wt = precise_tick(info['fields']['weapon']['m_flSimulationTime'], states['declared_server_interval'])
        io.require(pt == wt == state['pawn_simulation_tick_candidate'] == state['weapon_simulation_tick_candidate']
                   and state['source_component_identity_matches']
                   and raw['active_weapon_wire_handle'] == state['native_active_wire_handle'] ==
                   epoch['native_active_wire_handle'], 'Exact equal component epochs and native held identity required')
        result.append(dict(body_packet_label=raw['demo_label'],
                           body_server_tick=epoch['matched_packet_server_ticks'][0],
                           component_packet_label=state['entity_packet_label_candidate'],
                           component_server_tick=pt))
    return result


def load(native_ref, native, recipe_path, state_path):
    projection_ref = verify_projection(native_ref, native)
    er, epochs = document(recipe_path)
    sr, states = document(state_path)
    io.require(epochs['schema'] == 'native-resident-recipe-epoch-audit.v2'
               and states['schema'] == 'component-state-epoch-diagnostic.v2'
               and epochs['observation'] == states['observation'] == native_ref
               and states['recipe_epochs'] == er and epochs['source'] == states['source'] == native['demo'],
               'Exact same-observation current recipe/component audits required')
    for ref, name in [(epochs['producer'], 'audit_native_recipe_epochs_v2.py'),
                      (states['producer'], 'audit_component_state_epochs_v2.py')]:
        io.require(ref == io.pin(Path(__file__).with_name(name)), 'Frozen current epoch auditor required')
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['process_exit_code'] == 0 and all(native[k] for k in
               ('owned_process_closed', 'source_unchanged', 'runtime_unchanged', 'alias_removed',
                'fps_limit_controls_restored', 'adapter_sources_unchanged')),
               'Closed fully restored owned observations required')
    capture = Path(__file__).parent / 'current_capture_2000939'
    io.require(native['reader'] == io.pin(capture/'capture_readonly_pose_2000946_v8.py'),
               'Typed normal-step current collector required')
    normal_preroll(native, dict(capture_host=io.pin(capture/'capture_readonly_pose_step_2000946_v1.py'),
                               normal_step=io.pin(capture/'normal_step_preroll_2000946_v1.py'), preroll_rate=.125),
                   dict(starts=[w['requested_tick'] for w in native['running_windows']]))
    rows = [r for w in native['running_windows'] for r in w['rows']]
    refs = {json.dumps(r['graph_fields']['_simulation_time_primitive']['proof'], sort_keys=True) for r in rows}
    io.require(len(refs) == 1, 'One actual-process primitive proof required')
    expected = json.loads(next(iter(refs)))
    tr, types = io.document(expected['path'])
    io.require(tr == expected and types['qualified'] and types['producer_unchanged']
               and types['producer'] == io.pin(capture/'qualify_simulation_primitive_types_2000946_v1.py')
               and types['owned_process_birth_filetime'] == native['process_birth_filetime']
               and types['client'] == native['modules']['client.dll']
               and io.pin(types['client']['path']) ==
               {k: types['client'][k] for k in ('path', 'bytes', 'sha256')},
               'Loaded primitive proof must belong to this exact current process')
    validate_types(types['fields'])
    schema = io.pin(io.GAME/'bin/win64/schemasystem.dll')
    for field in types['fields']:
        module = field['owner_module']
        io.require({k: module[k] for k in ('path', 'bytes', 'sha256')} == schema,
                   'Exact installed schema module required')
    bindings = bind_rows(native, epochs, states, tr)
    return bindings, dict(recipe_epochs=er, component_state=sr, loaded_primitives=tr,
                          producer=io.pin(__file__), observation_partition=projection_ref, body_and_component_epochs_separate=True,
                          declared_server_interval=states['declared_server_interval'],
                          offsets_fitted=False, bone_evaluation_timestamp_qualified=False)
