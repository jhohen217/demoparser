"""Root-only post-render weapon matrix record; no body/visibility claim."""
from pathlib import Path
import importlib.util, sys

ROOT = Path('C:/demoparser/DemoWriter')
METRIC_PATH = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1/audit_named_weapon_root_only_14188_v1.py'
METRIC_SHA = '4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639'
EXPECTED_ITEMS = {42, 43, 45, 9, 61}
EXPECTED_MODELS = {
    42: 'weapons/models/knife/knife_default_ct/weapon_knife_default_ct.vmdl',
    43: 'weapons/models/grenade/flashbang/weapon_flashbang.vmdl',
    45: 'weapons/models/grenade/smokegrenade/weapon_smokegrenade.vmdl',
    9: 'weapons/models/awp/weapon_snip_awp.vmdl',
    61: 'weapons/models/usp_silencer/weapon_pist_usp_silencer.vmdl',
}

def load_metric():
    import hashlib
    require(hashlib.sha256(METRIC_PATH.read_bytes()).hexdigest().upper() == METRIC_SHA,
            'Frozen named weapon root metric changed')
    spec = importlib.util.spec_from_file_location('rootonly_metric_for_weapon_roots_v1', METRIC_PATH)
    mod = importlib.util.module_from_spec(spec); sys.modules[spec.name] = mod; spec.loader.exec_module(mod)
    return mod

def require(ok, message):
    if not ok: raise ValueError(message)

def audit_group(weapons, active_handle, sample, manifest):
    metric = load_metric()
    require(type(weapons) is list and len(weapons) == 5, 'Exactly five currently owned weapons required')
    handles = [w['pose']['row']['entity_handle'] for w in weapons]
    require(len(set(handles)) == 5 and handles.count(active_handle) == 1,
            'Owned weapon full handles are missing, duplicated, or lack the active knife')
    rows = []; callback_times = []
    seen_items = []
    for weapon in weapons:
        observed = weapon['pose']; pose = observed['row']; ident = weapon['identity']
        econ = weapon['econ_identity']; item = econ['item_definition_index']
        require(type(item) is int and item in EXPECTED_ITEMS, 'Unexpected carried item identity')
        require(weapon['model'] == EXPECTED_MODELS[item], 'Current shipped weapon model differs from item')
        require(pose['entity_handle'] == ident['handle'], 'Callback full handle differs from fresh inventory')
        callback_times.append(pose['demo_time_f32_bits'])
        require(pose['bone_order_sha256'] and pose['bone_count'] > 0, 'Named model order/count missing')
        model = next((m for m in manifest if m.get('model') == weapon['model']), None)
        require(model is not None and model['bone_order_sha256'] == pose['bone_order_sha256']
                and len(model['names']) == pose['bone_count'] and model['names'].count('weapon') == 1,
                'Callback model/order differs from pinned shipped manifest')
        mask = metric._valid_words(pose.get('valid_mask'), pose['bone_count'])
        root_index = model['names'].index('weapon')
        require(mask[root_index // 32] & (1 << (root_index % 32)), 'Named weapon root valid bit is absent')
        root = metric.metric.named_bone(pose, weapon['model'], 'weapon', manifest)  # v2: v1 called a name the loaded module lacks
        require(all(type(x) in (int, float) for x in root) and len(root) == 12,
                'Absolute named-root 3x4 matrix is malformed')
        rows.append({
            'full_handle': ident['handle'], 'active': ident['handle'] == active_handle,
            'identity': ident, 'econ_identity': econ, 'model': weapon['model'],
            'bone_count': pose['bone_count'], 'bone_order_sha256': pose['bone_order_sha256'],
            'named_root': 'weapon', 'named_root_index': root_index, 'root_world_3x4': root,
            'valid_mask_words_u32': list(mask), 'all_bones_valid_original': observed.get('all_bones_valid') is True,
            'invalid_bone_indices': observed.get('root_only_capture_observation', {}).get('invalid_bone_indices', []),
            'invalid_bone_names': observed.get('root_only_capture_observation', {}).get('invalid_bone_names', []),
            'callback_frame': pose['frame_id'], 'callback_server_tick': pose['server_tick'],
            'callback_time_f32_bits': pose['demo_time_f32_bits'],
            'original_strict_admission': observed.get('original_strict_admission'),
            'snapshot_native_cutoff_provenance': observed.get('snapshot_native_cutoff_provenance'),
        })
        seen_items.append(item)
    require(set(seen_items) == EXPECTED_ITEMS and len(seen_items) == len(set(seen_items)),
            'The exact five-item carried set differs')
    awps = [r for r in rows if r['econ_identity']['item_definition_index'] == 9]
    knives = [r for r in rows if r['active'] and r['econ_identity']['item_definition_index'] == 42]
    require(len(awps) == len(knives) == 1 and awps[0]['active'] is False,
            'Inactive AWP and active CT knife roles differ')
    # v2: a callback's server_tick is the NATIVE tick (public 1549 = native 115176 here); the public cursor is bound
    # outside this auditor (held-cursor reads before/after the group). v1 compared native to public and could never pass.
    require(len({r['callback_server_tick'] for r in rows}) == 1,
            'Weapon callbacks are not from one native server tick')
    require(len(set(callback_times)) == 1,
            'Weapon callback phase time bits differ within a held sample')
    return {
        'schema': 'named-weapon-roots-only-post-render-group.14188.v1',
        'scope': 'Five absolute named weapon-root matrices only; no body matrix, whole-rig, attachment, visibility, or physical acceptance claim.',
        'public_tick': sample['tick'], 'target_index': sample['target_index'],
        'active_knife_full_handle': active_handle, 'weapon_count': 5, 'weapons': rows,
        'shared_callback_time_f32_bits': callback_times[0],
        'same_callback_frame': False, 'all_five_root_bits_valid': True,
        'whole_weapon_skeleton_qualified': False, 'whole_body_qualified': False,
        'physical_attachment_acceptance': False, 'GPU_visibility': 'unproven', 'acceptance': False,
    }
