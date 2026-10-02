"""Two-pass, body-only view of the frozen evaluated-cache reader.

This narrow diagnostic deliberately does not relax the five-weapon reader.
It records a complete 94-bone SAS body cache only, with the same ownership,
loaded-module, engine-pause, client-context and two-pass guards. It makes no
claim about weapon roots, rendering, visibility, or acceptance.
"""
from __future__ import annotations
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.weapon_zoo import read_owned_evaluated_pose_cache_14188_v1 as full

SCHEMA = 'owned-evaluated-body-cache.14188.v1'

def require(ok, message):
    if not ok: raise ValueError(message)

def verify():
    schema, models, pins = full.verify()
    require(full.sha(full.__file__) == 'D0D615B05576F1BCEAF9D94AFDBBE1C0DD2E19CBCF1974C157253B86A724B73A',
            'Frozen full evaluated-cache reader changed')
    pins[str(Path(full.__file__).resolve())] = full.sha(full.__file__)
    pins[str(Path(__file__).resolve())] = full.sha(__file__)
    return schema, models, pins

def body_contract(contract, models):
    require(contract.get('schema') == 'evaluated-pose-cache-contract.14188.v1'
            and contract.get('phase') == full.PHASE
            and contract.get('acceptance') is False,
            'Frozen diagnostic cache contract required')
    require(type(contract.get('pins')) is dict and bool(contract['pins']), 'Provenance pins required')
    demo = contract['demo']
    require(full.sha(demo['path']) == demo['sha256'].upper()
            and contract['pins'].get(demo['path'], '').upper() == demo['sha256'].upper(),
            'Exact demo provenance changed')
    full.integer(contract['public_tick'], 0, 1000000, 'external requested tick')
    body = contract['body']
    require(body['model'] == full.base.SAS_MODEL and body['manifest_bone_count'] == 94,
            'SAS94 body required')
    full.integer(body['entity'], 1, 32767, 'entity')
    full.integer(body['serial'], 0, (1 << 17) - 1, 'serial')
    full.integer(body['full_handle'], 1, 0xfffffffd, 'full handle')
    full.integer(body['class_id'], 0, 65535, 'DEM class id provenance')
    require(body['full_handle'] == (body['serial'] << 15) | body['entity'], 'Native full generation differs')
    matches = [m for m in models if m['model'] == body['model']]
    require(len(matches) == 1, 'Exact body model missing/ambiguous')
    model = matches[0]
    require(len(model['names']) == len(model['parents']) == 94
            and model['names'][0] == 'root_motion' and model['parents'][0] == -1
            and body['bone_order_sha256'] == model['bone_order_sha256'],
            'SAS bone order/count differs')
    return body

def sample_body(reader, system, client, extent, schema, body):
    """Sample one full body cache with typed body-chain reads on both sides."""
    evidence={}
    try:
        first=full.scalar.sample_pawn(reader,system,client,extent,schema,body)
        evidence['body_identity_before']=first
        cache=full.cache_pass(reader,int(first['scene'],0),94,list(range(94)))
        evidence['body_cache']=cache
        require(cache.get('all_bones_valid') is True and len(cache.get('raw_entries',{}))==94,
                'Body cache does not have all 94 valid entries')
        second=full.scalar.sample_pawn(reader,system,client,extent,schema,body)
        evidence['body_identity_after']=second
        require(first==second,'Body identity/model/scene changed around complete cache read')
        return {'body':first,'body_cache':cache,'phase':full.PHASE,
                'weapon_roots_sampled':False,'renderer_output_correction_applied':False}
    except Exception as error:
        error.body_cache_evidence=evidence
        raise

def capture(args):
    schema, models, pins = verify()
    require(full.sha(args.contract) == args.contract_sha256.upper(), 'Body-cache contract changed')
    contract = json.loads(args.contract.read_text(encoding='utf-8'))
    body = body_contract(contract, models)
    require(all(full.sha(p) == h.upper() for p, h in contract['pins'].items()), 'Contract input pin changed')
    pins.update(contract['pins']); pins[str(args.contract.resolve())] = args.contract_sha256.upper()
    pins.update(full.build.verify_inputs())
    full.helper.raw.safe.safe_output(args.output)
    reader = full.build.Reader(args.pid)
    try:
        owner = full.owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token)
        exe = full.helper.raw.exact_executable(reader)
        modules = full.base.v4.v2.v1.modules(reader)
        admission = full.base.v4.v2.qualify_loaded_modules(reader, modules)
        client, engine = modules['client.dll'][0], modules['engine2.dll'][0]
        system = reader.verified_engine2_service(engine)[1]
        join = reader.verified_client_entity_system(client, system)
        extent = full.owned.module_size(reader, client)
        context = {'owner': owner, 'modules': {k: modules[k] for k in ('client.dll', 'engine2.dll')},
                   'animation_module': modules['animationsystem.dll'], 'executable': exe, 'entity_system_join': join}
        def fresh():
            now = full.base.v4.v2.v1.modules(reader)
            return {'owner': full.owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token),
                    'modules': {k: now[k] for k in ('client.dll', 'engine2.dll')},
                    'animation_module': now['animationsystem.dll'], 'executable': exe,
                    'entity_system_join': reader.verified_client_entity_system(client,
                        reader.verified_engine2_service(engine)[1])}
        def collect():
            return sample_body(reader,system,client,extent,schema,body)
        started = time.monotonic()
        result = full.helper.collect_two_pass(reader, client, engine, collect, fresh, context)
        require(time.monotonic() - started < 20, 'Body cache read exceeded 20 seconds')
        require(fresh() == context and full.helper.raw.exact_executable(reader) == exe
                and full.base.v4.v2.qualify_loaded_modules(reader, modules) == admission,
                'Final owned modules/executable differ')
        require(all(full.sha(p) == h.upper() for p, h in pins.items()), 'Body-cache source/proof changed')
        return {'schema': SCHEMA, 'phase': full.PHASE, 'process': {'pid': args.pid, **owner},
                'sources': pins, 'contract_sha256': args.contract_sha256.upper(),
                'candidate_sha256': contract['demo']['sha256'].upper(),
                'requested_external_public_tick': contract['public_tick'], 'public_tick': None,
                'modules': admission, 'entity_system_join': join,
                'engine_pause_two_pass': result, 'before': result['before'], 'after': result['after'],
                'two_pass_equal': True, 'body_count': 94, 'body_all_valid': True,
                'weapon_roots_qualified': False, 'native_function_calls': 0,
                'process_memory_writes': 0, 'images': 0, 'acceptance': False,
                'physical_acceptance': False, 'callback_phase_qualified': False}
    finally:
        reader.close()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid', type=int, required=True)
    p.add_argument('--expected-process-start-utc-ticks', type=int, required=True)
    p.add_argument('--owner-token', required=True)
    p.add_argument('--contract', type=Path, required=True)
    p.add_argument('--contract-sha256', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    full.helper.raw.safe.safe_output(args.output)
    try:
        result = capture(args)
    except Exception as error:
        row = {'schema': SCHEMA + '.failure', 'measurement_unadmitted': True,
               'acceptance': False, 'error': {'type': type(error).__name__, 'message': str(error)}}
        for key in ('engine_pause_two_pass_evidence', 'evaluated_pose_cache_evidence', 'evaluated_cache_evidence', 'body_cache_evidence'):
            if hasattr(error, key): row[key] = getattr(error, key)
        try: full.helper.raw.safe.save_failure(full.helper.raw.safe.safe_output(args.output), full.helper.copy(row))
        except Exception as failure: print('Body-cache failure retention failed: ' + str(failure), file=sys.stderr)
        raise
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False); stream.write('\n')
    print(json.dumps({'output': str(args.output), 'sha256': full.sha(args.output), 'acceptance': False}))

if __name__ == '__main__': main()
