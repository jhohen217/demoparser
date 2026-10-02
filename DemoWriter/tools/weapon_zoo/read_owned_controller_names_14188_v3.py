"""Owned reciprocal names under diagnostic engine identity/two-pass checks.

Frozen V1 sampling, schema, handle, UTF-8 and owner checks remain the source of
rows. Engine pause/context and client-pointer brackets stay strict; external
client integer tick/time drift is preserved and the original strict cursor
result is reported separately. No console calls, process writes, retries,
public-tick inference, or pose acceptance.
"""
import argparse, importlib.util, json, sys, time
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
OLD = Path(__file__).with_name('read_owned_controller_names_14188_v1.py')
OLD_SHA = 'F9B1673983676CD2AF22EF05A592A040526CF2EC339F46F15E39DF6DC4386136'
HELPER = Path(__file__).with_name('engine_pause_two_pass_14188_v2.py')
HELPER_SHA = '49BD823E51A9E3C93DEC435E51E194F84DC29B3533CB7B29D1F024B40FFD12B9'

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

old = load(OLD, 'engine_paused_names_frozen_v1')
old.require(old.sha(OLD) == OLD_SHA, 'Frozen reciprocal-name sampler changed')

def api():
    old.require(old.sha(HELPER) == HELPER_SHA, 'Qualified identity-diagnostic helper changed')
    return load(HELPER, 'engine_paused_names_two_pass_api')

def capture(args):
    helper = api()
    old.verify_schema()
    old.require(old.sha(old.WORLD) == old.WORLD_SHA, 'Frozen typed world API changed')
    world = old.load(old.WORLD, 'engine_paused_names_world_api')
    build, owned = world.build, world.owned
    pins = {str(p):old.sha(p) for p in [Path(__file__), OLD, old.WORLD, old.PROOF,
            Path(owned.__file__), Path(world.census.__file__),
            Path(sys.modules[world.census.identity.__module__].__file__)]}
    pins.update(helper.verify())
    pins.update(build.verify_inputs())
    owned.observer.verify_inputs()
    helper.raw.safe.safe_output(args.output)
    reader = build.Reader(args.pid)
    try:
        owner = owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token)
        executable = helper.raw.exact_executable(reader)
        modules = helper.raw.modules(reader)
        client, engine = modules['client.dll'][0], modules['engine2.dll'][0]
        _, system, _, _ = reader.verified_engine2_service(engine)
        anchor, _, _ = reader.verified_client_clock(client)
        join = reader.verified_client_entity_system(client, system)
        size = owned.module_size(reader, client)
        deadline = time.monotonic() + 20
        expected_context = {'owner':owner, 'modules':modules, 'executable':executable}
        def context():
            return {'owner':owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token),
                    'modules':owned.loaded_modules(reader), 'executable':executable}
        result = helper.collect_two_pass(reader, client, engine,
            lambda:old.sample(reader, system, client, size, world.census.identity, args.indices),
            context, expected_context)
        old.require(time.monotonic() < deadline, 'Controller census deadline')
        old.require(owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token) == owner
                    and helper.raw.exact_executable(reader) == executable
                    and helper.raw.modules(reader) == modules, 'Owner/executable/modules changed')
        old.require(reader.verified_engine2_service(engine)[1] == system
                    and reader.verified_client_entity_system(client, system) == join, 'Entity system changed')
        old.require(all(old.sha(p) == h for p,h in pins.items()), 'Name evidence source changed')
        return {'schema':'owned-reciprocal-controller-name-census.14188.v3',
            'process':{'pid':args.pid, **owner}, 'sources':pins,
            'before':result['before'], 'after':result['after'], 'two_pass_equal':True,
            'entity_system_join':join, 'engine_pause_two_pass':result,
            'client_clock_anchor':anchor,
            'strict_client_cursor_equal':result['strict_client_cursor_equal'],
            'original_strict_guard_would_reject':result['original_strict_guard_would_reject'],
            'original_strict_rejection_reasons':result['original_strict_rejection_reasons'],
            'raw_clock_bracket':[r['client_after'] for r in result['observations']],
            'public_tick_scope':'caller fresh demo_marktick bracket required; no internal tick mapping',
            'native_calls_or_writes':False, 'acceptance':False}
    finally:
        reader.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--expected-process-start-utc-ticks', type=int, required=True)
    parser.add_argument('--owner-token', required=True)
    parser.add_argument('--indices', type=lambda s:[int(x) for x in s.split(',')], default=old.ROSTER)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    helper = api()
    helper.raw.safe.safe_output(args.output)
    try:
        result = capture(args)
    except Exception as error:
        evidence = getattr(error, 'engine_pause_two_pass_evidence', None)
        if evidence is not None:
            try:
                helper.raw.safe.save_failure(helper.raw.safe.safe_output(args.output), {
                    'schema':'engine-paused-controller-census-failure.14188.v3',
                    'original_output':str(args.output),
                    'failure':{'type':type(error).__name__, 'message':str(error)},
                    'engine_pause_two_pass':evidence, 'acceptance':False, 'measurement_unadmitted':True})
            except Exception as diagnostic_error:
                print('Name failure retention error: '+str(diagnostic_error), file=sys.stderr)
        raise
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(result, output, indent=2, allow_nan=False)
        output.write('\n')
    print(json.dumps({'path':str(args.output), 'sha256':old.sha(args.output),
                      'engine_pause_qualified':True, 'native_calls_or_writes':False}))

if __name__ == '__main__':
    main()
