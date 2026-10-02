"""Bounded raw AWP phase operands, wrapped by the frozen V1 sample guards.

This reader makes only memory reads. It records raw controller/context words;
it does not evaluate a phase, call an engine function, write process memory,
or claim animation/visibility acceptance.
"""
from __future__ import annotations

import argparse
import ctypes as C
import hashlib
import json
import math
import struct
import sys
from pathlib import Path
from ctypes import wintypes as W

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / 'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
sys.path.insert(0, str(ROOT / 'tools'))
from weapon_zoo import read_owned_anim_controller_words_14188_v1 as v1

STATIC_PROOF = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/current-awp-context-getter-static-v1.json'
STATIC_PROOF_SHA = 'DE94CE8A370AE96FC42AF0EB99335122BC9CCD5A993495EDDE151C2249CBD6C3'
SCHEMA = HERE / 'current14188-world-schema-v1.json'
SCHEMA_SHA = '4BB55EDBADD211C198F00ECBEFA8DF4CD465C73F086C7DC004CE332A49D0052C'
AWP_VTABLE_RVA = 0x1BDCBB8
AWP_LOCATOR_RVA = 0x1EF3E50
GETTER_SLOT = 0x1F8
GETTER_RVA = 0x448060
GETTER_CODE = bytes.fromhex('488bc1c3')
PROVIDER_DISP = 0x30
CONTROLLER_PROVIDER_SLOT = 8
CONTEXT_VALUES = 0x240
CONTEXT_DIRTY = 0x250
GLOBAL_INDEX0 = 0x21BB0A8
MAX_USER_ADDRESS = 0x7FFFFFFFFFFF


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def read_exact(reader, address, size, label):
    require(type(address) is int and 0x10000 < address <= MAX_USER_ADDRESS,
            f'Invalid {label} address')
    raw = reader.read(address, size)
    require(type(raw) is bytes and len(raw) == size, f'Incomplete {label} read')
    return raw


def pointer(reader, address, label):
    value = struct.unpack('<Q', read_exact(reader, address, 8, label))[0]
    require(0x10000 < value <= MAX_USER_ADDRESS and value % 8 == 0,
            f'Invalid {label} pointer')
    return value


def verify_static():
    require(sha(STATIC_PROOF) == STATIC_PROOF_SHA, 'Pinned AWP context proof changed')
    proof = json.loads(STATIC_PROOF.read_text(encoding='utf-8'))
    bind = proof['actual_native_binding']
    getter = proof['context_getter']
    chain = proof['controller_provider_chain']
    require(proof['schema'] == 'current14188-awp-context-getter-static.v1'
            and proof['binary_sha256'].upper() == v1.build.CLIENT_SHA256.upper(),
            'Static AWP proof build differs')
    require(bind['vtable_rva'] == hex(AWP_VTABLE_RVA)
            and bind['locator_rva'] == hex(AWP_LOCATOR_RVA)
            and bind['object_suboffset'] == 0,
            'Static AWP RTTI binding differs')
    require(getter['vtable_slot'] == hex(GETTER_SLOT)
            and getter['target_rva'] == hex(GETTER_RVA)
            and getter['target_bytes'].lower() == GETTER_CODE.hex()
            and getter['instructions'] == ['MOV RAX, RCX', 'RET'],
            'Static context-getter proof differs')
    require(chain['operation'] == 'Read qword controller+8; if nonnull read qword pointee+0x30.',
            'Static controller/provider chain differs')
    require(sha(SCHEMA) == SCHEMA_SHA, 'Current entity schema changed')
    return proof


def provider_chain(reader, system, controller, entity, handle, client, extent):
    holder = pointer(reader, controller + CONTROLLER_PROVIDER_SLOT, 'controller provider holder')
    provider = pointer(reader, holder + PROVIDER_DISP, 'controller context provider')
    require(provider == entity, 'Context provider is not the exact freshly bound AWP entity')
    live = v1.owned.identity(reader, system, handle & 0x7FFF, client, extent)
    require(live['handle'] == handle and int(live['entity'], 0) == entity
            and live['rtti']['name'] == '.?AVC_WeaponAWP@@'
            and int(live['rtti']['vtable'], 0) == client + AWP_VTABLE_RVA
            and int(live['rtti']['locator'], 0) == client + AWP_LOCATOR_RVA,
            'Fresh provider RTTI/full generation/vtable differs')
    require(type(live['rtti'].get('object_suboffset')) is int
            and live['rtti']['object_suboffset'] == 0,
            'AWP provider subobject offset differs')
    table_slot = client + AWP_VTABLE_RVA + GETTER_SLOT
    table_target = pointer(reader, table_slot, 'AWP context getter vtable target')
    require(table_target == client + GETTER_RVA, 'AWP context getter target differs')
    code = read_exact(reader, table_target, len(GETTER_CODE), 'AWP context getter code')
    require(code == GETTER_CODE, 'AWP context getter bytes differ')
    return {'controller': controller, 'holder': holder, 'provider': provider,
            'provider_handle': live['handle'], 'provider_identity': live,
            'vtable': client + AWP_VTABLE_RVA, 'locator': client + AWP_LOCATOR_RVA,
            'getter_slot_address': table_slot, 'getter_target': table_target,
            'getter_code_hex': code.hex(), 'object_suboffset': 0}


def raw_operands(reader, controller, provider, client):
    c8 = read_exact(reader, controller + 0xC8, 4, 'controller C8')
    context = read_exact(reader, provider + CONTEXT_VALUES, 16, 'context 240-24F')
    dirty = read_exact(reader, provider + CONTEXT_DIRTY, 1, 'context dirty byte')
    global_index0 = read_exact(reader, client + GLOBAL_INDEX0, 4, 'global index0 selector')
    c8_f32 = struct.unpack('<f', c8)[0]
    v0 = struct.unpack('<f', context[0:4])[0]
    v1 = struct.unpack('<f', context[8:12])[0]
    require(math.isfinite(c8_f32) and math.isfinite(v0) and math.isfinite(v1),
            'Nonfinite phase operand float')
    return {'controller_c8': {'raw_hex': c8.hex(), 'f32': c8_f32},
            'context_240_24f': {'raw_hex': context.hex(),
                'float_240': struct.unpack('<f', context[0:4])[0],
                'u32_244': struct.unpack('<I', context[4:8])[0],
                'float_248': struct.unpack('<f', context[8:12])[0],
                'u32_24c': struct.unpack('<I', context[12:16])[0]},
            'context_250_dirty_byte': {'raw_hex': dirty.hex(), 'u8': dirty[0]},
            'client_global_21bb0a8': {'raw_hex': global_index0.hex(),
                'i32': struct.unpack('<i', global_index0)[0]}}


def sample_with_operands(reader, system, client, extent, animation_base,
                         animation_size, record, pid, owner, receipt_sha, schema):
    """Run original V1 sample on both sides of a typed, read-only snapshot."""
    before = v1.sample(reader, system, client, extent, animation_base,
                       animation_size, record, pid, owner, receipt_sha, schema)
    entity = int(before['weapon']['entity'], 0)
    handle = before['weapon']['handle']
    controller = int(before['pointer_acquisition']['before']['animation_controller_ptr'], 0)
    chain_before = provider_chain(reader, system, controller, entity, handle, client, extent)
    values = raw_operands(reader, controller, chain_before['provider'], client)
    chain_after = provider_chain(reader, system, controller, entity, handle, client, extent)
    after = v1.sample(reader, system, client, extent, animation_base,
                      animation_size, record, pid, owner, receipt_sha, schema)
    require(before == after, 'Original V1 sample changed around phase operands')
    require(chain_before == chain_after, 'Provider identity/RTTI/getter chain moved around operands')
    return {'original_v1_before': before, 'phase_operands': values,
            'provider_chain_before': chain_before, 'provider_chain_after': chain_after,
            'original_v1_after': after, 'original_sample_stable': True,
            'provider_chain_stable': True,
            'interpretation': 'Raw operands only; no evaluated cycle, phase, cause, or pose claim'}


def qualify_loaded_modules(reader, loaded):
    """Restore V1's initial path/hash gate for all three required modules."""
    owned = v1.owned
    expected = {
        'client.dll': ((owned.GAME / 'csgo/bin/win64/client.dll').resolve(), v1.build.CLIENT_SHA256),
        'engine2.dll': ((owned.GAME / 'bin/win64/engine2.dll').resolve(), v1.build.ENGINE2_SHA256),
        'animationsystem.dll': ((owned.GAME / 'bin/win64/animationsystem.dll').resolve(), v1.stage.ANIM_SHA256),
    }
    require(type(loaded) is dict and set(loaded) == set(expected),
            'Exact client/engine/animation module set required')
    rows = {}
    for name, (path, expected_hash) in expected.items():
        base, actual_path = loaded[name]
        require(Path(actual_path).resolve() == path, f'Initial {name} loaded path differs')
        actual_hash = reader.module_sha256(base)[1].upper()
        require(actual_hash == expected_hash.upper(), f'Initial {name} module hash differs')
        require(sha(path) == expected_hash.upper(), f'Initial {name} installed image hash differs')
        rows[name] = {'base': hex(base), 'path': str(path), 'sha256': actual_hash}
    return rows


def capture(a):
    require(type(a.target_index) is int and 0 <= a.target_index < 32768,
            'Invalid target entity index')
    schema, pins = v1.verify()
    proof = verify_static()
    require(sha(a.binding_receipt) == a.binding_receipt_sha256.upper(), 'World binding changed')
    receipt = json.loads(a.binding_receipt.read_text(encoding='utf-8'))
    expected = receipt['process']
    require(expected['pid'] == a.pid and expected['created_utc_ticks'] == a.expected_process_start_utc_ticks
            and expected['owner_token'] == a.owner_token, 'World binding owner differs')
    require(receipt['schema'] == 'owned-world-HUD-engine-pause-census.14188.v7'
            and receipt['diagnostic_only'] is True and receipt['no_native_calls_or_writes'] is True
            and receipt['acceptance'] is False, 'Current diagnostic binding required')
    records = [r for r in receipt['after']['world_weapons'] if r['identity']['index'] == a.target_index]
    require(len(records) == 1, 'Exact bound weapon missing')
    record = records[0]
    require(record['identity']['valid'] is True and record['presentation']['owner']['valid'] is True
            and record['econ_identity']['item_definition_index'] == 9
            and record['econ_identity']['subclass_id'] == 2473296462,
            'Exact AWP/econ/full-owner binding required')
    pins[str(Path(a.binding_receipt).resolve())] = sha(a.binding_receipt)
    pins[str(STATIC_PROOF.resolve())] = STATIC_PROOF_SHA
    pins[str(SCHEMA.resolve())] = SCHEMA_SHA
    pins[str(Path(__file__).resolve())] = sha(__file__)
    reader = v1.build.Reader(a.pid)
    try:
        owned = v1.owned
        owner = owned.owned_process(reader, a.expected_process_start_utc_ticks, a.owner_token)
        def exact_executable():
            length = W.DWORD(32768)
            buf = C.create_unicode_buffer(length.value)
            query = reader.k.QueryFullProcessImageNameW
            query.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
            require(query(reader.handle, 0, buf, C.byref(length))
                    and Path(buf.value).resolve() == owned.EXE.resolve()
                    and sha(owned.EXE) == owned.EXE_SHA,
                    'Owned executable path/hash differs')
            return {'path': str(Path(buf.value).resolve()), 'sha256': owned.EXE_SHA}
        executable = exact_executable()
        loaded = v1.modules(reader)
        module_admission = qualify_loaded_modules(reader, loaded)
        require(owner == {k: v for k, v in expected.items() if k != 'pid'},
                'Fresh owner command/birth differs from binding')
        for row in module_admission.values():
            pins[row['path']] = row['sha256']
        pins[str(owned.EXE.resolve())] = owned.EXE_SHA.upper()
        client = loaded['client.dll'][0]; engine = loaded['engine2.dll'][0]
        anim = loaded['animationsystem.dll'][0]
        extent = owned.module_size(reader, client); animsize = owned.module_size(reader, anim)
        system = reader.verified_engine2_service(engine)[1]
        join = reader.verified_client_entity_system(client, system)
        context = {'owner': owner, 'modules': {k: loaded[k] for k in ('client.dll', 'engine2.dll')},
                   'animation_module': loaded['animationsystem.dll'],
                   'entity_system_join': join}
        def context_reader():
            now = v1.modules(reader)
            return {'owner': owned.owned_process(reader, a.expected_process_start_utc_ticks, a.owner_token),
                    'modules': {k: now[k] for k in ('client.dll', 'engine2.dll')},
                    'animation_module': now['animationsystem.dll'],
                    'entity_system_join': reader.verified_client_entity_system(
                        client, reader.verified_engine2_service(engine)[1])}
        require(context_reader() == context, 'Initial owner/module/entity-system context differs')
        def collect():
            return sample_with_operands(reader, system, client, extent, anim, animsize,
                record, a.pid, owner, a.binding_receipt_sha256, schema)
        observation = v1.pause.collect_two_pass(reader, client, engine, collect,
                                                context_reader, context)
        require(context_reader() == context and observation['sampled_state_equal'] is True,
                'Final context or two-pass sample changed')
        require(exact_executable() == executable and v1.modules(reader) == loaded,
                'Final executable/module identity differs')
        require(qualify_loaded_modules(reader, loaded) == module_admission,
                'Final loaded module path/hash differs')
        require(all(sha(p) == pin for p, pin in pins.items()), 'Reader/proof source changed')
        return {'schema': 'owned-awp-phase-operands.14188.v2', 'source_pins': pins,
            'executable': executable,
            'static_proof_sha256': STATIC_PROOF_SHA, 'binding_receipt': {
                'path': str(Path(a.binding_receipt).resolve()),
                'sha256': a.binding_receipt_sha256.upper()},
            'owner': owner, 'modules': module_admission,
            'entity_system_join': join, 'observation': observation,
            'public_tick': None, 'operand_semantics': 'raw observations only; unresolved',
            'native_function_calls': 0, 'process_memory_writes': 0,
            'images': 0, 'acceptance': False, 'physical_acceptance': False}
    finally:
        reader.close()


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
    v1.failure.safe_output(a.output)
    try:
        result = capture(a)
    except Exception as error:
        evidence = {'schema': 'owned-awp-phase-operands-failure.14188.v2',
                    'error': {'type': type(error).__name__, 'message': str(error)},
                    'measurement_unadmitted': True, 'acceptance': False}
        if hasattr(error, 'engine_pause_two_pass_evidence'):
            evidence['engine_pause_two_pass'] = error.engine_pause_two_pass_evidence
        sidecar = a.output.with_name(a.output.stem + '-failure.json')
        try:
            v1.failure.safe_output(sidecar)
            v1.failure.save_failure(sidecar, v1.failure.json_copy(evidence, [0]))
        except Exception as persist:
            print('Diagnostic retention failed: ' + str(persist), file=sys.stderr)
        raise
    v1.failure.safe_output(a.output)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False); f.write('\n')
    print(json.dumps({'output': str(a.output), 'sha256': sha(a.output),
                      'acceptance': False, 'images': 0}))


if __name__ == '__main__':
    main()
