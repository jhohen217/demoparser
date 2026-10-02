"""Add raw owner-pawn model-state operands to the frozen AWP phase/root reader.

This is a read-only, two-pass diagnostic. It does not derive a corrected pose,
call an engine function, write process memory, render, or claim acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
CP = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
sys.path.insert(0, str(ROOT / 'tools'))
from weapon_zoo import read_owned_awp_phase_operands_14188_v4 as v4

SCHEMA = HERE / 'current14188-world-schema-v1.json'
SCHEMA_SHA = '4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C'
SCENE_PROOF = ROOT / 'reports/build-transition-14188-20261001/scene-rtti-ancestry-v1.json'
SCENE_PROOF_SHA = '6737E0CD3E551A3B32836852AF92D49F0811629D80FDA93D0F9A061628CA4586'
SAS_MODEL = 'agents/models/ctm_sas/ctm_sas.vmdl'
SAS_MANIFEST = HERE / 'attachment-model-orders-14188-v4.json'
SAS_MANIFEST_SHA = '54E75743EB37BC695DFCD1ABB1B259F071EA203153C17B39D952B0AFFD0E9864'
SCENE_TYPES = {
    '.?AVCSkeletonInstance@@': (0x1C3EEC8, 0x1F0AFD8),
    '.?AVNetworkVar_m_skeletonInstance@CBodyComponentSkeletonInstance@@': (0x1ACAE48, 0x1EB8F60),
}
BODY_COMPONENT_RTTI = '.?AVCBodyComponentBaseAnimGraph@@'
PAWN_RTTI = '.?AVC_CSPlayerPawn@@'
ORIGINAL_ROOT_SCENE = v4.root_scene_operands
ORIGINAL_SAMPLE = v4.v2.sample_with_operands
_capture_active = False
_sample_active = False
_active_context = None

require = v4.require
sha = v4.sha


def verify():
    inherited = v4.verify()
    require(sha(SCHEMA) == SCHEMA_SHA, 'Current world schema changed')
    require(sha(SCENE_PROOF) == SCENE_PROOF_SHA, 'Current scene ancestry proof changed')
    require(sha(SAS_MANIFEST) == SAS_MANIFEST_SHA, 'SAS bone manifest changed')
    schema_doc = json.loads(SCHEMA.read_text(encoding='utf-8'))
    schema = schema_doc['classes']
    expected_fields = {
        'C_BaseEntity': {'m_CBodyComponent': 48, 'm_pGameSceneNode': 816},
        'CGameSceneNode': {'m_pOwner': 48, 'm_pParent': 56, 'm_angRotation': 184,
                           'm_vecAbsOrigin': 200, 'm_angAbsRotation': 212},
        'CSkeletonInstance': {'m_modelState': 320},
        'CModelState': {'m_ModelName': 168, 'm_flRootBoneOffset_x': 232,
                        'm_flRootBoneOffset_y': 236, 'm_flRootBoneOffset_z': 240,
                        'm_nRootBoneOffsetResetSerialNumber': 244},
    }
    for class_name, fields in expected_fields.items():
        actual = schema[class_name]['fields']
        require(all(actual.get(k) == v for k, v in fields.items()),
                'Pinned schema offset differs: ' + class_name)
    proof = json.loads(SCENE_PROOF.read_text(encoding='utf-8'))
    require(proof['image_sha256'].upper() == v4.v2.v1.build.CLIENT_SHA256.upper(),
            'Scene proof belongs to a different client image')
    for name, (vt, loc) in SCENE_TYPES.items():
        rows = [r for r in proof['rows'] if r['name'] == name and r['object_suboffset'] == 0
                and int(r['locator_rva'], 0) == loc and hex(vt) in r['vtable_rvas']]
        require(len(rows) == 1 and any(a['name'] == '.?AVCSkeletonInstance@@'
                    and a['mdisp'] == 0 and a['pdisp'] == -1 for a in rows[0]['ancestry']),
                'Scene RTTI pair lacks pinned primary skeleton ancestry: ' + name)
    models = json.loads(SAS_MANIFEST.read_text(encoding='utf-8'))['models']
    matches = [m for m in models if m['model'] == SAS_MODEL]
    require(len(matches) == 1, 'Unique exact SAS model entry required')
    model = matches[0]
    names, parents = model.get('names'), model.get('parents')
    require(type(names) is list and len(names) == 94 and names.count('root_motion') == 1
            and names.index('root_motion') == 0 and type(parents) is list and len(parents) == 94
            and parents[0] == -1, 'SAS root_motion order/parent differs')
    return schema, model, inherited | {
        str(SCHEMA.resolve()): SCHEMA_SHA,
        str(SCENE_PROOF.resolve()): SCENE_PROOF_SHA,
        str(SAS_MANIFEST.resolve()): SAS_MANIFEST_SHA,
        str(Path(__file__).resolve()): sha(__file__),
    }


def _f32_words(raw, count, label):
    require(type(raw) is bytes and len(raw) == count * 4, 'Invalid ' + label + ' byte width')
    values = struct.unpack('<' + 'f' * count, raw)
    require(all(math.isfinite(v) for v in values), 'Nonfinite ' + label)
    return list(values)


def owner_body_pass(reader, system, client, extent, record, schema, model):
    presentation = record['presentation']
    owner_ref = presentation['owner']
    owner_handle = presentation['owner_handle']
    require(owner_ref.get('valid') is True and type(owner_handle) is int
            and owner_handle not in (0, 0xFFFFFFFE, 0xFFFFFFFF)
            and owner_ref.get('handle') == owner_handle
            and (owner_ref.get('index') is None
                 or (type(owner_ref.get('index')) is int
                     and owner_ref['index'] == (owner_handle & 0x7FFF))),
            'AWP owner full-handle binding is invalid')
    index = owner_handle & 0x7FFF
    owner = v4.v2.v1.owned.identity(reader, system, index, client, extent)
    owner_entity = int(owner_ref['entity'], 0)
    owner_identity = int(owner_ref['identity'], 0)
    require(owner['valid'] is True and owner['handle'] == owner_handle
            and int(owner['entity'], 0) == owner_entity
            and int(owner['identity'], 0) == owner_identity
            and owner['rtti']['name'] == PAWN_RTTI
            and owner_ref['rtti']['name'] == PAWN_RTTI,
            'Fresh owner pawn identity/generation/RTTI differs')

    entity_fields = schema['C_BaseEntity']['fields']
    scene_fields = schema['CGameSceneNode']['fields']
    model_state_fields = schema['CModelState']['fields']
    body_component = v4.v2.pointer(reader, owner_entity + entity_fields['m_CBodyComponent'],
                                   'owner body component')
    body_rtti = v4.v2.v1.owned.rtti(reader, body_component, client, extent)
    require(body_rtti['name'] == BODY_COMPONENT_RTTI and body_rtti['object_suboffset'] == 0,
            'Owner body-component RTTI differs')
    scene = v4.v2.pointer(reader, owner_entity + entity_fields['m_pGameSceneNode'],
                          'owner scene')
    scene_rtti = v4.v2.v1.owned.rtti(reader, scene, client, extent)
    scene_pair = SCENE_TYPES.get(scene_rtti['name'])
    require(scene_pair is not None
            and int(scene_rtti['vtable'], 0) - client == scene_pair[0]
            and int(scene_rtti['locator'], 0) - client == scene_pair[1]
            and scene_rtti['object_suboffset'] == 0,
            'Owner scene RTTI is not an exact primary skeleton type')
    require(v4.v2.pointer(reader, scene + scene_fields['m_pOwner'], 'owner scene backlink')
            == owner_entity, 'Owner scene backlink differs')
    parent = struct.unpack('<Q', v4.v2.read_exact(
        reader, scene + scene_fields['m_pParent'], 8, 'owner scene parent'))[0]
    require(parent == 0 or 0x10000 < parent <= v4.v2.MAX_USER_ADDRESS,
            'Invalid owner scene parent pointer')
    require(parent == 0, 'Expected unparented player body scene')

    model_state = scene + schema['CSkeletonInstance']['fields']['m_modelState']
    name_address = v4.v2.v1.owned.pointer(reader, model_state + model_state_fields['m_ModelName'])
    require(0x10000 < name_address <= v4.v2.MAX_USER_ADDRESS,
            'Invalid unaligned owner model-name address')
    model_name = reader.string(name_address)
    require(model_name == SAS_MODEL, 'Current owner pawn model is not the pinned SAS model')
    count = struct.unpack('<H', v4.v2.read_exact(reader, scene + 0x1D4, 2,
                                                  'owner bone count'))[0]
    require(count == 94, 'Owner SAS bone count differs from manifest')
    bone_buffer = v4.v2.pointer(reader, scene + 0x1C0, 'owner evaluated bone buffer')
    mask_pointer = v4.v2.pointer(reader, scene + 0x1C8, 'owner valid-mask pointer')
    mask_raw = v4.v2.read_exact(reader, mask_pointer, 12, 'owner validity mask words')
    mask_words = struct.unpack('<3I', mask_raw)
    require(mask_words[0] & 1, 'SAS root_motion valid bit absent')
    rotation_raw = v4.v2.read_exact(reader, scene + scene_fields['m_angRotation'], 12,
                                    'owner scene angles')
    rotation = _f32_words(rotation_raw, 3, 'owner scene angles')
    abs_origin_raw = v4.v2.read_exact(reader, scene + scene_fields['m_vecAbsOrigin'], 12,
                                      'owner scene absolute origin')
    abs_origin = _f32_words(abs_origin_raw, 3, 'owner scene absolute origin')
    abs_rotation_raw = v4.v2.read_exact(reader, scene + scene_fields['m_angAbsRotation'], 12,
                                        'owner scene absolute angles')
    abs_rotation = _f32_words(abs_rotation_raw, 3, 'owner scene absolute angles')
    offsets_raw = v4.v2.read_exact(reader, model_state + model_state_fields['m_flRootBoneOffset_x'],
                                   12, 'owner model root offsets')
    offsets = _f32_words(offsets_raw, 3, 'owner model root offsets')
    reset_serial_raw = v4.v2.read_exact(
        reader, model_state + model_state_fields['m_nRootBoneOffsetResetSerialNumber'],
        4, 'owner root-offset reset serial')
    reset_serial = struct.unpack('<I', reset_serial_raw)[0]
    root_raw = v4.v2.read_exact(reader, bone_buffer, 32, 'owner evaluated root_motion bytes')
    root_words = _f32_words(root_raw, 8, 'owner evaluated root_motion transform')
    return {
        'owner_full_handle': owner_handle,
        'owner_identity': owner,
        'owner_model': model_name,
        'body_component': hex(body_component),
        'body_component_rtti': body_rtti,
        'scene': hex(scene),
        'scene_rtti': scene_rtti,
        'scene_owner': hex(owner_entity),
        'scene_parent': hex(parent),
        'bone_count': count,
        'root_bone': {'name': 'root_motion', 'index': 0,
                      'parent': model['parents'][0], 'valid': True},
        'valid_mask_raw_hex': mask_raw.hex(),
        'valid_mask_u32_words': list(mask_words),
        'bone_buffer': hex(bone_buffer),
        'm_angRotation_raw_hex': rotation_raw.hex(),
        'm_angRotation_f32': rotation,
        'm_vecAbsOrigin_raw_hex': abs_origin_raw.hex(),
        'm_vecAbsOrigin_f32': abs_origin,
        'm_angAbsRotation_raw_hex': abs_rotation_raw.hex(),
        'm_angAbsRotation_f32': abs_rotation,
        'model_state_root_offsets_raw_hex': offsets_raw.hex(),
        'model_state_root_offsets_f32': offsets,
        'root_offset_reset_serial_raw_hex': reset_serial_raw.hex(),
        'root_offset_reset_serial_u32': reset_serial,
        'evaluated_root_motion_raw_hex': root_raw.hex(),
        'evaluated_root_motion_words_f32': root_words,
        'world_transform_composition': 'unresolved; raw owner fields only',
    }


def _wrapped_root_scene(reader, entity, scene, schema):
    require(_active_context is not None, 'Owner body callback lacks active sample context')
    result = ORIGINAL_ROOT_SCENE(reader, entity, scene, schema)
    record, system, client, extent, model = _active_context
    before = owner_body_pass(reader, system, client, extent, record, schema, model)
    after = owner_body_pass(reader, system, client, extent, record, schema, model)
    require(before == after, 'Owner pawn/body/scene/root operands moved across read passes')
    result['owner_body_operands'] = {
        'before': before, 'after': after, 'two_pass_equal': True,
        'source_boundary': 'same paused native sample callback as the AWP read',
        'world_transform_composition': 'unresolved; no derived transform claimed',
        'native_acceptance': False,
    }
    return result


def sample_with_operands(reader, system, client, extent, animation_base,
                         animation_size, record, pid, owner, receipt_sha, schema):
    global _sample_active, _active_context
    require(not _sample_active and v4.root_scene_operands is ORIGINAL_ROOT_SCENE,
            'Foreign or reentrant V4 owner-body callback')
    expected_sample = sample_with_operands if _capture_active else ORIGINAL_SAMPLE
    require(v4.v2.sample_with_operands is expected_sample,
            'Foreign V2 sample callback')
    schema_doc, model, _ = verify()
    require(schema == schema_doc, 'Runtime schema differs from pinned current schema')
    _sample_active = True
    _active_context = (record, system, client, extent, model)
    v4.root_scene_operands = _wrapped_root_scene
    try:
        result = v4.sample_with_operands(reader, system, client, extent,
            animation_base, animation_size, record, pid, owner, receipt_sha, schema)
        require(result['root_scene_operands']['owner_body_operands']['two_pass_equal'] is True,
                'Owner body sample is not two-pass stable')
        return result
    finally:
        v4.root_scene_operands = ORIGINAL_ROOT_SCENE
        _active_context = None
        _sample_active = False


def capture(a):
    global _capture_active
    schema, model, pins = verify()
    require(not _capture_active and not _sample_active
            and v4.v2.sample_with_operands is ORIGINAL_SAMPLE,
            'Foreign or reentrant V2 capture callback')
    _capture_active = True
    v4.v2.sample_with_operands = sample_with_operands
    try:
        result = v4.v2.capture(a)
        require(all(sha(p) == h for p, h in pins.items()),
                'Owner-body source or proof changed during capture')
        result['schema'] = 'owned-awp-phase-root-owner-body-operands.14188.v5'
        result['source_pins'].update(pins)
        result['owner_body_scope'] = {
            'model': SAS_MODEL, 'bone_count': 94, 'root_bone': 'root_motion index0',
            'fields': ['CGameSceneNode.m_angRotation', 'CModelState.m_flRootBoneOffset_x/y/z',
                       'CModelState.m_nRootBoneOffsetResetSerialNumber'],
            'interpretation': 'raw body/owner operands only; no composition or causal claim',
            'native_acceptance': False, 'physical_acceptance': False,
        }
        return result
    finally:
        v4.v2.sample_with_operands = ORIGINAL_SAMPLE
        v4.root_scene_operands = ORIGINAL_ROOT_SCENE
        _active_context = None
        _capture_active = False


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid', type=int, required=True)
    p.add_argument('--expected-process-start-utc-ticks', type=int, required=True)
    p.add_argument('--owner-token', required=True)
    p.add_argument('--target-index', type=int, required=True)
    p.add_argument('--binding-receipt', type=Path, required=True)
    p.add_argument('--binding-receipt-sha256', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    v4.v2.v1.failure.safe_output(a.output)
    try:
        result = capture(a)
    except Exception as error:
        evidence = {'schema': 'owned-awp-phase-root-owner-body-failure.14188.v5',
                    'error': {'type': type(error).__name__, 'message': str(error)},
                    'measurement_unadmitted': True, 'acceptance': False,
                    'original_output': str(a.output)}
        for attr in ('engine_pause_two_pass_evidence', 'root_scene_operand_evidence'):
            if hasattr(error, attr):
                evidence[attr] = getattr(error, attr)
        try:
            sidecar = v4.v2.v1.failure.safe_output(a.output)
            v4.v2.v1.failure.save_failure(sidecar, v4.v2.v1.failure.json_copy(evidence, [0]))
        except Exception as persist:
            print('Diagnostic retention failed: ' + str(persist), file=sys.stderr)
        raise
    v4.v2.v1.failure.safe_output(a.output)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps({'output': str(a.output), 'sha256': sha(a.output),
                      'acceptance': False, 'images': 0}))


if __name__ == '__main__':
    main()
