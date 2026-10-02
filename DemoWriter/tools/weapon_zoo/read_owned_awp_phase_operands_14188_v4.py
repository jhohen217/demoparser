"""Read-only AWP phase plus evaluated root/scene operands; no render-output read."""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from weapon_zoo import read_owned_awp_phase_operands_14188_v2 as v2

CP = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
HERE = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
PINS = {
    Path(v2.__file__): '5EFFE8D6137EF4363A6C5A1F2A79D3C76859CBCD0A31EFBF57DFC960415731D7',
    CP / 'current14188-awp-root-operand-layout-v1.json': '330568390CAF0210A83AE6470C25C6CDE1B83D53EDD64A476203FA9FF8E17C6E',
    CP / 'current14188-awp-root-static-trace-v1.json': '91CD56025798E6D095F74DDCE9F07A594C43D230B9D8373443CE1800549059D9',
    HERE / 'attachment-model-orders-14188-awp-v2.json': '1FB905E7555A310D291C79B8289EBA1B80948B2CCE1F97A7BDFF5F396CD36EDB',
}
MODEL_NAMES = ['weapon', 'weapon_offset', 'clip', 'rail', 'bolt_action', 'trigger', 'ag1_hand_r']
ORIGINAL_SAMPLE = v2.sample_with_operands
ORIGINAL_RAW = v2.raw_operands
_capture_active = False
_sample_active = False
require = v2.require
sha = v2.sha


def verify():
    require(all(sha(p) == pin for p, pin in PINS.items()), 'Pinned V4 parent/layout/model proof changed')
    manifest = json.loads((HERE / 'attachment-model-orders-14188-awp-v2.json').read_text())
    models = [r for r in manifest['models'] if r['model'] == v2.v1.AWP_MODEL]
    require(len(models) == 1 and models[0]['names'] == MODEL_NAMES
            and models[0]['parents'] == [-1, 0, 1, 1, 3, 1, 1], 'Exact current AWP bone order differs')
    layout = json.loads((CP / 'current14188-awp-root-operand-layout-v1.json').read_text())
    require(layout['named_root'] == {'name': 'weapon', 'index': 0, 'parent': -1,
            'required_valid_mask_bit': 0, 'expected_model_bone_count': len(MODEL_NAMES)},
            'Pinned named root layout differs')
    return {str(p.resolve()): pin for p, pin in PINS.items()} | {str(Path(__file__).resolve()): sha(__file__)}


def transform(raw, label):
    values = struct.unpack('<8f', raw)
    require(all(math.isfinite(v) for v in values), 'Nonfinite ' + label + ' transform')
    return {'raw_hex': raw.hex(), 'position_f32': list(values[:3]),
            'scale_f32': values[3], 'rotation_f32': list(values[4:]),
            'layout': 'position[3], scale, rotation[4]; eight exact little-endian F32 words'}


def root_scene_pass(reader, entity, scene, schema):
    require(v2.pointer(reader, entity + schema['C_BaseEntity']['fields']['m_pGameSceneNode'],
                       'fresh weapon scene') == scene, 'Fresh scene pointer moved')
    require(v2.pointer(reader, scene + schema['CGameSceneNode']['fields']['m_pOwner'],
                       'fresh scene owner') == entity, 'Fresh scene owner moved')
    model_field = (scene + schema['CSkeletonInstance']['fields']['m_modelState']
                   + schema['CModelState']['fields']['m_ModelName'])
    # CUtlSymbolLarge stores a character address, not an aligned object pointer.
    # Reuse the original qualified V1 string-address reader inside its brackets.
    model_pointer = v2.v1.owned.pointer(reader, model_field)
    require(0x10000 < model_pointer <= v2.MAX_USER_ADDRESS,
            'Invalid fresh model name character address')
    model = reader.string(model_pointer)
    require(model == v2.v1.AWP_MODEL, 'Fresh exact AWP model differs')
    count = struct.unpack('<H', v2.read_exact(reader, scene + 0x1D4, 2, 'bone count'))[0]
    require(count == len(MODEL_NAMES), 'Exact AWP bone count must be seven')
    bones = v2.pointer(reader, scene + 0x1C0, 'evaluated bone buffer')
    mask_pointer = v2.pointer(reader, scene + 0x1C8, 'evaluated bone valid mask')
    mask = v2.read_exact(reader, mask_pointer, 4, 'evaluated bone mask word')
    mask_word = struct.unpack('<I', mask)[0]
    require(mask_word & 1 == 1, 'Required named weapon root validity bit absent')
    scene_raw = v2.read_exact(reader, scene + 0x10, 32, 'scene transform')
    root_raw = v2.read_exact(reader, bones, 32, 'evaluated weapon root')
    return {'entity': hex(entity), 'scene': hex(scene), 'model': model,
            'bone_names': MODEL_NAMES, 'bone_count': count,
            'bone_buffer': hex(bones), 'valid_mask_pointer': hex(mask_pointer),
            'valid_mask_raw_hex': mask.hex(), 'valid_mask_u32': mask_word,
            'required_named_root': {'name': 'weapon', 'index': 0, 'valid': True},
            'unused_invalid_bone_indices': [i for i in range(count) if not (mask_word & (1 << i))],
            'scene_transform': transform(scene_raw, 'scene'),
            'evaluated_root_bone': transform(root_raw, 'evaluated root')}


def root_scene_operands(reader, entity, scene, schema):
    before = after = None
    try:
        before = root_scene_pass(reader, entity, scene, schema)
        after = root_scene_pass(reader, entity, scene, schema)
        require(before == after, 'Root/scene pointer, count, mask or operand bytes moved')
        return {'before': before, 'after': after, 'root_scene_chain_stable': True,
                'render_output_basis_read': False, 'callback_phase_qualified': False,
                'physical_acceptance': False}
    except Exception as error:
        error.root_scene_operand_evidence = {'before': before, 'after': after,
            'measurement_unadmitted': True, 'physical_acceptance': False}
        raise


def sample_with_operands(reader, system, client, extent, animation_base,
                         animation_size, record, pid, owner, receipt_sha, schema):
    """Add operands inside V2's unchanged V1/provider before/after brackets."""
    global _sample_active
    require(not _sample_active and v2.raw_operands is ORIGINAL_RAW,
            'Foreign or reentrant V2 operand callback')
    entity = int(record['identity']['entity'], 0)
    scene = int(record['presentation']['scene'], 0)
    observed = []
    def with_root(actual_reader, controller, provider, actual_client):
        require(actual_reader is reader and provider == entity and actual_client == client,
                'V2 callback context differs')
        values = ORIGINAL_RAW(actual_reader, controller, provider, actual_client)
        observed.append(root_scene_operands(reader, entity, scene, schema))
        return values
    _sample_active = True
    v2.raw_operands = with_root
    try:
        result = ORIGINAL_SAMPLE(reader, system, client, extent, animation_base,
            animation_size, record, pid, owner, receipt_sha, schema)
        require(len(observed) == 1, 'Exactly one V2 operand callback required')
        return result | {'root_scene_operands': observed[0]}
    finally:
        v2.raw_operands = ORIGINAL_RAW
        _sample_active = False


def capture(a):
    global _capture_active
    pins = verify()
    require(not _capture_active and v2.sample_with_operands is ORIGINAL_SAMPLE,
            'Foreign or reentrant V2 capture callback')
    _capture_active = True
    v2.sample_with_operands = sample_with_operands
    try:
        result = v2.capture(a)
        require(all(sha(p) == h for p, h in pins.items()), 'V3 source/proof changed during capture')
        result['schema'] = 'owned-awp-phase-root-scene-operands.14188.v4'
        result['source_pins'].update(pins)
        result['root_scene_scope'] = ('Evaluated weapon root and scene basis raw operands only; '
            'no render-output+0x30 read, no final render correction or callback-phase equality claim')
        return result
    finally:
        v2.sample_with_operands = ORIGINAL_SAMPLE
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
    v2.v1.failure.safe_output(a.output)
    try:
        result = capture(a)
    except Exception as error:
        evidence = {'schema': 'owned-awp-phase-root-scene-failure.14188.v4',
            'error': {'type': type(error).__name__, 'message': str(error)},
            'measurement_unadmitted': True, 'acceptance': False,
            'original_output': str(a.output)}
        for attr in ('engine_pause_two_pass_evidence', 'root_scene_operand_evidence'):
            if hasattr(error, attr): evidence[attr] = getattr(error, attr)
        try:
            sidecar = v2.v1.failure.safe_output(a.output)
            v2.v1.failure.save_failure(sidecar, v2.v1.failure.json_copy(evidence, [0]))
        except Exception as persist:
            print('Diagnostic retention failed: ' + str(persist), file=sys.stderr)
        raise
    v2.v1.failure.safe_output(a.output)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False); f.write('\n')
    print(json.dumps({'output': str(a.output), 'sha256': sha(a.output), 'acceptance': False, 'images': 0}))


if __name__ == '__main__':
    main()
