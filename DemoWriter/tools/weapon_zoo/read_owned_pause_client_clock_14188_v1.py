"""Three owned read-only engine/client-clock brackets; never a public-tick admission.

Engine fields come only from the pinned existing pause reader's read_snapshot.
Client fields come only from the pinned World2 owned.clock. Moving values are
retained diagnostics; this neither invokes nor relaxes selector/body guards.
"""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import struct
import sys
import time
from ctypes import wintypes as W
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT/'reports/build-transition-14188-20261001/corrected-wa-native-noimage-v1'
WORLD = HERE/'read_owned_world_14188_v2.py'
PAUSE = Path('H:/ag2-parity/native-finalization-20260930/owned-native-import-run-14188-cpu-v10-selector-capture-v1/inputs/pause-reader/pause_state_reader_v3-14188.py')
PROOF = PAUSE.with_name('engine-demo-pause-state-static-proof-v3-14188.json')
SAFE = HERE/'read_world_failure_evidence_14188_v1.py'
PINS = {
    str(WORLD): '6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84',
    str(PAUSE): 'F28CD2F8A35E7BED72AF2AA9FA6575DCFAFD222946D1E4530D6358E5337E7FB8',
    str(PROOF): 'B613D34D3AABDC053CFFD1E8C435F2026F88041172FFB406823D1FCB7C6E405D',
    str(ROOT/'tools/native_build_14188.py'): 'C8574621B90B25A7FF45554BEB951A589FACE00B1CD1B2A90C4A59FEA4FB96E9',
    str(ROOT/'tools/read_owned_body_context_14188_v7.py'): 'DAF0DF742106A3CFD194AC501B9C9D07088EE5ED96E4C6D6EF376643EDBFBE24',
    str(SAFE): '3C602934AF17DF80140506A9E0AEA262D0DB1F08EF5376BE658F1C35C859F4C9',
}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()

def load(p, name):
    require(sha(p) == PINS[str(p)], 'Source pin differs: ' + str(p))
    s = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m

world = load(WORLD, 'raw_pause_clock_world2')
pause = load(PAUSE, 'raw_pause_clock_engine_api')
safe = load(SAFE, 'raw_pause_clock_safe_output')

def verify():
    for p, pin in PINS.items():
        require(sha(p) == pin, 'Source pin differs: ' + p)
    proof = pause.validate_static_inputs()
    pins = {**PINS, **world.build.verify_inputs(), str(Path(__file__)): sha(__file__)}
    for row in proof.get('staticReceipts', []):
        pins[str(Path(row['path']))] = row['sha256'].upper()
    return pins

class MemoryAPI:
    """Adapt only the existing read API; no engine call, memory write or new offset."""
    def __init__(self, reader): self.reader = reader
    def read_bytes(self, address, size):
        result = self.reader.read(address, size)
        require(type(result) is bytes and len(result) == size, 'Incomplete engine diagnostic read')
        return result

def clock(reader, client):
    raw = world.owned.clock(reader, client)
    return {**raw, 'client_time_f32_hex': struct.pack('<f', raw['client_time']).hex(),
            'time_bits_source': 'Exact IEEE754 float32 re-encoding of original owned.clock decoded read'}

def collect(reader, client, engine, interval_ms):
    """Fixed three brackets with original native read guards; no held-field equality."""
    require(type(interval_ms) is int and 0 <= interval_ms <= 1000, 'Interval must be0..1000ms')
    memory = MemoryAPI(reader)
    rows = []
    identity = None
    start = time.monotonic_ns()
    for i in range(3):
        before_start = time.monotonic_ns()
        before = clock(reader, client)
        engine_start = time.monotonic_ns()
        state = pause.read_snapshot(memory, engine)
        after_start = time.monotonic_ns()
        after = clock(reader, client)
        end = time.monotonic_ns()
        if identity is None: identity = state
        else: require(pause.same_indirection_identity(identity, state), 'Engine indirection identity changed between samples')
        rows.append({'sample': i+1, 'chronology_ns_from_start': {
            'client_before_started': before_start-start, 'engine_snapshot_started': engine_start-start,
            'client_after_started': after_start-start, 'bracket_ended': end-start},
            'client_before': before, 'engine': state, 'client_after': after,
            'client_cursor_changed_fields': [k for k in ('pointer','client_time','client_tick') if before[k] != after[k]],
            'client_frame_changed': before['client_frame'] != after['client_frame']})
        if i < 2 and interval_ms: time.sleep(interval_ms/1000)
    return rows

def exact_executable(reader):
    length = W.DWORD(32768)
    buf = C.create_unicode_buffer(length.value)
    q = reader.k.QueryFullProcessImageNameW
    q.argtypes = [W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
    require(q(reader.handle, 0, buf, C.byref(length)) and Path(buf.value).resolve() == world.owned.EXE.resolve()
            and sha(world.owned.EXE) == world.owned.EXE_SHA, 'Owned executable path/hash differs')
    return {'path': str(Path(buf.value).resolve()), 'sha256': world.owned.EXE_SHA}

def modules(reader):
    result = world.owned.loaded_modules(reader)
    client, cp = result['client.dll']; engine, ep = result['engine2.dll']
    require(cp.resolve() == (world.owned.GAME/'csgo/bin/win64/client.dll').resolve()
            and ep.resolve() == (world.owned.GAME/'bin/win64/engine2.dll').resolve(), 'Loaded module path differs')
    require(reader.module_sha256(client)[1].lower() == world.build.CLIENT_SHA256
            and reader.module_sha256(engine)[1].lower() == world.build.ENGINE2_SHA256, 'Loaded module hash differs')
    return result

def capture(args):
    require(type(args.pid) is int and args.pid > 0 and type(args.expected_process_start_utc_ticks) is int
            and args.expected_process_start_utc_ticks > 0, 'Exact positive PID/birth required')
    require(type(args.interval_ms) is int and 0 <= args.interval_ms <= 1000, 'Interval must be0..1000ms')
    safe.safe_output(args.output)
    pins = verify()
    reader = world.build.Reader(args.pid)
    try:
        owner = world.owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token)
        executable = exact_executable(reader)
        before_modules = modules(reader)
        client = before_modules['client.dll'][0]; engine = before_modules['engine2.dll'][0]
        # This original API qualifies the exact RIP/global/field layout. Its
        # derived paused value is retained, never required or used for admission.
        verified_before = reader.verified_client_clock(client)[0]
        rows = collect(reader, client, engine, args.interval_ms)
        verified_after = reader.verified_client_clock(client)[0]
        require(world.owned.owned_process(reader, args.expected_process_start_utc_ticks, args.owner_token) == owner,
                'Exact process birth/token changed')
        require(exact_executable(reader) == executable and modules(reader) == before_modules, 'Executable/modules changed')
        require(all(sha(p) == pin for p,pin in pins.items()), 'Diagnostic source/proof changed')
        return {'schema': 'owned-engine-client-clock-diagnostic.14188.v1',
                'process': {'pid': args.pid, **owner}, 'executable': executable,
                'loaded_modules': {k:{'base':hex(v[0]),'path':str(v[1])} for k,v in before_modules.items()},
                'source_pins': pins, 'client_clock_anchor_before': verified_before,
                'client_clock_anchor_after': verified_after, 'samples': rows,
                'measurement_unadmitted': True, 'acceptance': False, 'images': 0,
                'public_demo_tick': None, 'public_tick_relation': 'unproven; raw engine/client values are not public labels',
                'scope': 'Three raw brackets; moving client/engine fields retained. Original selector/body paused/cursor guards are unchanged and not invoked.',
                'native_function_calls': 0, 'process_memory_writes': 0, 'netcon_calls': 0,
                'entity_reads': 0, 'recipe_or_pose_reads': 0}
    finally:
        reader.close()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pid', type=int, required=True)
    p.add_argument('--expected-process-start-utc-ticks', type=int, required=True)
    p.add_argument('--owner-token', required=True)
    p.add_argument('--interval-ms', type=int, default=100)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    result = capture(args)
    safe.safe_output(args.output)
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')
    print(json.dumps({'path': str(args.output), 'sha256': sha(args.output), 'samples': 3,
                      'measurement_unadmitted': True, 'acceptance': False}))

if __name__ == '__main__': main()
