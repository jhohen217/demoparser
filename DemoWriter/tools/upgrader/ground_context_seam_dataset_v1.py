"""Append original-source ground context to unchanged native seam measurements.

Both endpoints use the actual source-bound body sampler time. Native bones
never choose a context. All rows, existing exclusions and rate values remain.
Unqualified history is explicit and cannot become a calibrated pass.
"""
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v3 import document
from . import component_seam_dataset_v10 as previous
from .source_ground_intents_v1 import load as load_ground

KNOWN={'settled_grounded','landing_recovery','airborne','nonliving'}
REQUIRED_DOMAINS=('settled_grounded>settled_grounded','landing_recovery>landing_recovery')


def dependencies():
    root=Path(__file__).parent
    return previous.dependencies()+[io.pin(root/name)for name in (
        'component_seam_dataset_v10.py','source_ground_intents_v1.py','audit_source_ground_history_v1.py',
        'build_landing_source_context_profile_v1.py','clip_metadata_stream_v1.py','weapon_model_resources_v1.py',
        'audit_component_state_epochs_v4.py','checkpoint_field_observations_v1.py','current_graph_resource_bank_v1.py',
        'ground_context_validation_plan_v1.py','native_reference_binding_2000947_v1.py',
        'calibrate_component_observer_seams_v8.py','compare_component_observer_seams_v8.py')]


def check_dependencies(expected):
    io.require(expected==dependencies(),'Frozen source-ground seam dataset dependencies changed')


def load_audit(path,phase_path,ground_ref,profile_ref):
    ref,audit,native=previous.load_audit(path,phase_path)
    io.require(io.pin(ground_ref['path'])==ground_ref and io.pin(profile_ref['path'])==profile_ref,
               'Exact declared ground-history/context profile required')
    model,proof=load_ground(ground_ref['path'],profile_ref['path'])
    hr,history=io.document(ground_ref['path'])
    io.require(hr==ground_ref and history['source']==audit['source']==proof['original_source'],
               'Ground history must describe the original source,not a substituted candidate')
    raw=[row for window in native['running_windows']for row in window['rows']]
    io.require(raw and len(raw)==len(audit['source_phase_rows'])and
        all(row['pawn']==history['pawn']and row['pawn_wire_handle']==history['pawn_wire_handle']for row in raw),
        'Complete same-pawn/generation original-source ground history required')
    contexts=[]
    for row,sampled in zip(raw,audit['source_phase_rows']):
        io.require((row['demo_label'],row['client_frame'])==(sampled['label'],sampled['client_frame']),
                   'Exact original body phase/native row required')
        contexts.append(dict(label=sampled['label'],client_frame=sampled['client_frame'],
            body_sample=model.at_body_sample(sampled['body_sampler'],proof['declared_interval'])))
    return ref,dict(audit,source_ground_proof=proof,source_ground_rows=contexts),native


def condition(rows,contexts):
    first={}
    for row in contexts:first.setdefault(row['label'],row['body_sample'])
    result=[]
    for original in rows:
        row=dict(original)
        if row['group']is not None:
            before,after=first[row['previous_demo_label']],first[row['demo_label']]
            domain=before['context']+'>'+after['context']
            qualified=before['context']in KNOWN and after['context']in KNOWN
            row.update(source_ground_context=dict(before=before,after=after,domain=domain,
                qualified=qualified,source_clock_added_offset=0,measured_bones_used=False))
            row['group']+='|ground_phase:'+domain
        result.append(row)
    return result


def measured_rows(audit,eligibility,starts,policy):
    return condition(previous.measured_rows(audit,eligibility,starts,policy),audit['source_ground_rows'])


complete_partitions=previous.complete_partitions
