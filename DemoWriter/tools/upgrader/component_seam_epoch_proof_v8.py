"""Bind every seam sample to separate recipe and typed live-component epochs.

These checks establish packet provenance and held identity only. They do not
turn simulation time or the observer clock into a bone evaluation timestamp.
"""
import hashlib
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v2 import document
from .partition_native_observation_v1 import verify as verify_projection
from .qualify_component_identity_epoch_v3 import normal_preroll, precise_tick
from .current_capture_2000939.qualify_simulation_primitive_types_2000947_v1 import validate_types


from .component_seam_epoch_proof_v1 import bind_rows

def validate_combined_rows(rows):
    for row in rows:
        owned=row['graph_fields']['_owned_phase_read_bracket']
        io.require(owned==dict(native_graph_member=False,retained_owned_handle=True,reopened_by_pid=False,
            incarnation_and_liveness_checked_before_and_after=True,original_recipe_pose_and_clock_checks_unchanged=True),
            'Exact retained-handle paired observation proof required')
        h=row['graph_fields']['_observed_body_pose_history']
        io.require(h['two_pass_equal'] and h['body_and_eye_observed_in_same_recipe_pose_bracket'],
            'Full same-frame body/eye pairing required')

def validate_scene_rows(rows):
    profile = io.pin(Path(__file__).parent/'profiles/scene_transform_history_2000947_v3.json')
    for row in rows:
        scene = row['graph_fields']['_observed_body_pose_history']['scene_transform_history']
        raw = bytes.fromhex(scene['header_hex'])
        value = raw[0x12] & 7
        value = value-8 if value & 4 else value
        io.require(scene['reset_profile'] == profile and scene['selector_from_original_paired_header'] and
            scene['selector_raw'] == raw[0x12] and scene['selector_signed'] == value and
            scene['active_entries_two_pass_equal'] and
            [h['mode'] for h in scene['histories']] == list(range(2 if raw[0x10] & 0x20 else 1)),
            'Original paired scene selector and all real contexts required')


def validate_prediction_rows(native,rows,profile_ref):
    control=native['demo_prediction_control']
    io.require(native['demo_prediction_control_restored']and control['restored']and
        control['name']=='cl_demo_predict'and control['restored_value']==control['original']and control['actual']in(0,1),
        'Observed and restored default/disabled demo prediction required')
    for row in rows:
        prediction=row['graph_fields']['_demo_prediction_state']
        io.require(prediction['schema']=='paired-demo-prediction-state.2000947.v1'and prediction['two_pass_equal']and
            prediction['profile']==profile_ref and prediction['type_i16']==3 and prediction['value_i32']==control['actual']and
            prediction['named_predictable_flags']==dict(pawn=0,weapon=0),
            'Every accepted pawn and weapon must use the observed nonpredictable branch')


def load(native_ref, native, recipe_path, state_path):
    projection_ref = verify_projection(native_ref, native)
    er, epochs = document(recipe_path)
    sr, states = document(state_path)
    io.require(epochs['schema'] == 'native-resident-recipe-epoch-audit.v2'
               and states['schema'] == 'component-state-epoch-diagnostic.v2'
               and epochs['observation'] == states['observation'] == native_ref
               and states['recipe_epochs'] == er and epochs['source'] == states['source'] == native['demo'],
               'Exact same-observation current recipe/component audits required')
    for ref, name in [(epochs['producer'], 'audit_native_recipe_epochs_v4.py'),
                      (states['producer'], 'audit_component_state_epochs_v4.py')]:
        io.require(ref == io.pin(Path(__file__).with_name(name)), 'Frozen current epoch auditor required')
    io.require(native['state'] == 'observations_collected' and not native['failures']
               and native['process_exit_code'] == 0 and all(native[k] for k in
               ('owned_process_closed', 'source_unchanged', 'runtime_unchanged', 'alias_removed',
                'fps_limit_controls_restored', 'adapter_sources_unchanged')),
               'Closed fully restored owned observations required')
    capture = Path(__file__).parent / 'current_capture_2000939'
    families=[('capture_readonly_pose_2000947_v2.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v2.py'),('capture_readonly_pose_2000947_v3.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v3.py'),('capture_readonly_pose_2000947_v4.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v4.py'),('capture_readonly_pose_2000947_v5.py','capture_readonly_pose_step_2000946_v4.py','normal_step_preroll_2000947_v4.py')]
    selected=[family for family in families if native['reader']==io.pin(capture/family[0])]
    io.require(len(selected)==1,'Typed normal-step current collector required')
    family=selected[0]
    normal_preroll(native, dict(capture_host=io.pin(capture/family[1]),
                               normal_step=io.pin(capture/family[2]), preroll_rate=.125),
                   dict(starts=[w['requested_tick'] for w in native['running_windows']]))
    rows = [r for w in native['running_windows'] for r in w['rows']]
    prediction_profile=io.pin(Path(__file__).parent/'profiles/demo_prediction_2000947_v1.json')
    validate_prediction_rows(native,rows,prediction_profile)
    validate_combined_rows(rows)
    validate_scene_rows(rows)
    refs = {json.dumps(r['graph_fields']['_simulation_time_primitive']['proof'], sort_keys=True) for r in rows}
    io.require(len(refs) == 1, 'One actual-process primitive proof required')
    expected = json.loads(next(iter(refs)))
    tr, types = io.document(expected['path'])
    io.require(tr == expected and types['qualified'] and types['producer_unchanged']
               and types['producer'] == io.pin(capture/'qualify_simulation_primitive_types_2000947_v1.py')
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
    return bindings, dict(prediction_profile=prediction_profile,network_recipe_branch_observed=True,
                          network_recipe_consumption_qualified=False,recipe_epochs=er, component_state=sr, loaded_primitives=tr,
                          producer=io.pin(__file__), observation_partition=projection_ref, body_and_component_epochs_separate=True,
                          declared_server_interval=states['declared_server_interval'],
                          offsets_fitted=False, bone_evaluation_timestamp_qualified=False)
