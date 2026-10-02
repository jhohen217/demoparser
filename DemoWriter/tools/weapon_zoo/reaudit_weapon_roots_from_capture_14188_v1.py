"""Offline re-audit of a retained weapons-only post-render capture, with the correct tick binding.

The live root auditor (audit_named_weapon_roots_only_14188_v1) compared each callback's NATIVE
server tick with the PUBLIC demo tick and so rejected a valid group. The original body-anchored
metric instead requires every weapon callback to share the body callback's native tick and time
bits. With no body callback requested, this re-audit requires, from the retained raw files only:

* all five weapon callbacks share one native server tick and one f32 time (bits),
* each callback's clock observation strictly matches the external owned clock (time AND tick),
* the public cursor read exactly the sample tick before and after the group,
* full handle, designer/model, bone order/count from the pinned model manifest, and a valid
  named `weapon` bone (extracted by the original pinned metric's named_bone).

It writes a candidate measurement in the comparator's schema and nothing else; no acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path('C:/demoparser/DemoWriter')
R = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
METRIC = R / 'audit_named_weapon_attachment_14188_v3.py'
MODEL = R / 'attachment-model-orders-14188-awp-defaultct-v1.json'
GROUP_SCHEMA = 'named-weapon-roots-only-post-render-group.14188.v1'


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()


def require(ok, m):
    if not ok:
        raise ValueError(m)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod)
    return mod


def reaudit(run_dir: Path, label: str, sample_tick: int) -> dict:
    metric = load(METRIC, 'reaudit_named_metric_v3')
    manifest = metric.models(MODEL)
    before = json.loads((run_dir / f'{label}-before.json').read_text(encoding='utf-8-sig'))
    target = before['target']
    carried = [target['active'], *target['inactive_same_owner']]
    by_handle = {w['identity']['handle']: w for w in carried}
    require(len(by_handle) == 5, 'Fresh inventory is not exactly five carried weapons')
    active_handle = target['active']['identity']['handle']
    rows, ticks, times = [], set(), set()
    for i in range(5):
        lines = [json.loads(l) for l in (run_dir / f'{label}-weapon-{i}.jsonl').read_text().splitlines() if l.strip()]
        poses = [x for x in lines if x.get('kind') == 'pose']
        end = [x for x in lines if x.get('kind') == 'capture_end']
        require(len(poses) == 1 and len(end) == 1 and end[0].get('complete') is True
                and end[0].get('dropped_samples') == 0 and end[0].get('invalid_samples') == 0,
                f'weapon-{i}: capture is not one complete undropped sample')
        pose = poses[0]
        clock = json.loads((run_dir / f'{label}-weapon-{i}-clock-observation.json').read_text(encoding='utf-8-sig'))
        require(clock.get('strict_external_time_match') is True and clock.get('strict_external_tick_match') is True
                and clock['callback_time_f32_bits'] == pose['demo_time_f32_bits']
                and clock['external_clock']['client_tick'] == pose['server_tick'],
                f'weapon-{i}: callback clock is not strictly bound to the owned external clock')
        w = by_handle.get(pose['entity_handle'])
        require(w is not None, f'weapon-{i}: callback full handle is not a fresh carried weapon')
        model = w['presentation']['scene_model_name']
        root = metric.named_bone(pose, model, 'weapon', manifest)
        ticks.add(pose['server_tick']); times.add(pose['demo_time_f32_bits'])
        rows.append({'full_handle': pose['entity_handle'], 'active': pose['entity_handle'] == active_handle,
                     'identity': w['identity'], 'econ_identity': w['econ_identity'], 'model': model,
                     'named_root': 'weapon', 'root_world_3x4': root, 'valid_mask_words_u32': pose['valid_mask'],
                     'bone_count': pose['bone_count'], 'bone_order_sha256': pose['bone_order_sha256'],
                     'callback_server_tick': pose['server_tick'], 'callback_time_f32_bits': pose['demo_time_f32_bits'],
                     'callback_frame': pose['frame_id']})
    require(len(ticks) == 1 and len(times) == 1, 'The five callbacks do not share one native tick/time')
    receipt = json.loads((run_dir / 'attachment-validation-receipt.json').read_text(encoding='utf-8-sig'))
    phase = [x for x in receipt.get('awp_phase_samples', []) if x.get('label') == label]
    require(phase and phase[0]['tick_before']['demo_tick_reads'] == [sample_tick, sample_tick]
            and phase[0]['tick_after']['demo_tick_reads'] == [sample_tick, sample_tick],
            'Public cursor was not held at the sample tick around the group')
    return {'schema': GROUP_SCHEMA, 'public_tick': sample_tick, 'callback_native_tick': ticks.pop(),
            'callback_time_f32_bits': times.pop(), 'active_knife_full_handle': active_handle,
            'weapons': rows, 'source': 'offline re-audit of retained raw capture files',
            'whole_weapon_skeleton_qualified': False, 'GPU_visibility': 'unproven', 'acceptance': False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run-dir', type=Path, required=True)
    ap.add_argument('--label', default='Awp326Direct1549-r0')
    ap.add_argument('--tick', type=int, default=1549)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    require(not a.out.exists(), 'Refusing to overwrite')
    group = reaudit(a.run_dir, a.label, a.tick)
    files = sorted(p for p in a.run_dir.iterdir() if p.name.startswith(a.label))
    out = {'measurements': [group], 'inputs': {str(p): sha(p) for p in files + [a.run_dir / 'attachment-validation-receipt.json']},
           'metric': {'path': str(METRIC), 'sha256': sha(METRIC)}, 'model_manifest': {'path': str(MODEL), 'sha256': sha(MODEL)},
           'acceptance': False}
    with a.out.open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(out, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'callback_native_tick': group['callback_native_tick'],
                      'weapons': [(w['econ_identity']['item_definition_index'], w['active']) for w in group['weapons']]}))


if __name__ == '__main__':
    main()
