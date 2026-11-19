"""Keep genuine and separately qualified model-derived current references distinct."""
from .current_capture_2000938 import destination_dockcase_v1 as io
GENUINE_SCHEMAS = {'owned-readonly-genuine-control-playback.2000947.v1'}

def reference_recording(plan):
    if 'reference_recording'in plan:return plan['reference_recording']
    return plan['genuine_recording']

def validate_reference(plan,audit_ref,audit,observation):
    """Keep derived references distinct and require their independent native proof."""
    if plan.get('reference_kind','genuine')=='genuine':
        io.require(observation['schema']in GENUINE_SCHEMAS and audit['source']==audit['candidate'],
            'Genuine calibration requires untouched genuine playback')
        return None
    io.require(plan['reference_kind']=='derived_model_only'and
        observation['schema']=='owned-readonly-derived-control-playback.2000947.v1',
        'Explicit qualified derived playback reference required')
    provenance=observation['recording_provenance']
    ref,qualification=io.document(plan['reference_qualification']['path'])
    io.require(ref==plan['reference_qualification']and
        qualification['schema']=='model-only-reference-native-qualification.2000947.v1'and
        qualification['native_model_resource_cache_checks_passed']and
        qualification['all_source_weapon_handles_match']and
        qualification['observation']==audit['observation']and qualification['source_weapon_audit']==audit_ref and
        qualification['derivation']==provenance['derivation']and
        qualification['reference']==audit['candidate']==reference_recording(plan)and
        qualification['parent_source']==audit['source']==provenance['parent_source'],
        'Derived reference qualification or provenance differs')
    current,derivation=io.document(provenance['derivation']['path'])
    io.require(current==provenance['derivation'],'Derived control receipt changed')
    if derivation['schema']=='model-only-derived-agent-control.v2':
        from .current_capture_2000939.validate_recorded_reference_2000946_v2 import validate
    else:
        from .current_capture_2000939.validate_recorded_reference_2000946_v1 import validate
    validated=validate(derivation,current)
    normalized=dict(provenance)
    normalized['actors']={int(k):v for k,v in provenance['actors'].items()}
    io.require(validated==normalized,'Derived control admission changed')
    return ref
