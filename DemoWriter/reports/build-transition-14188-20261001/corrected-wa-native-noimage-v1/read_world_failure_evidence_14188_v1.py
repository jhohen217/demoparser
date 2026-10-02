"""Fail-only evidence for unchanged frozen World2/World4 readers.

No extra process reads, retries, or altered admission. The original exception
is reraised after a create-new sidecar of existing, allowlisted traceback locals.
Successful reader output and stdout come from the original main unchanged.
"""
import argparse
import hashlib
import importlib.util
import json
import math
import stat
import sys
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCRATCH = ROOT / '.scratch'
READERS = {
    'world2': (HERE / 'read_owned_world_14188_v2.py', '6F23C05BF18E1D60CA8453377613AB2B71A2D6216E713373C53AE767F4E41D84'),
    'world4': (HERE / 'read_owned_world_14188_v4.py', '573572F1E2C83294A97AFAB081F8E18CB45038C2BF47EDA0CC5499EBB56CEE40'),
}
WORLD3 = (HERE / 'read_owned_world_14188_v3.py', 'A436A039805A63E4A4857CF8153E54C5644A0C7D507F19041C04BBC41084DA91')
ALLOWED = {
    'acquire': ('clocks', 'first', 'second', 'comparison', 'summary', 'actor_summaries', 'obs_before', 'obs_after', 'raw', 'body_observations', 'render_observations'),
    'capture': ('owner', 'modules', 'pins', 'system', 'join', 'client', 'extent', 'result'),
    'enriched': ('result', 'observations', 'final'),
}
MAX_ITEMS = 250000
MAX_BYTES = 16 * 1024 * 1024

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest().upper()

def verify(kind):
    path, pin = READERS[kind]
    pins = {str(path): pin}
    if kind == 'world4':
        pins[str(WORLD3[0])] = WORLD3[1]
    for p, h in pins.items():
        require(sha(p) == h, 'Frozen reader differs: ' + p)
    return pins

def safe_output(output):
    """Require an existing, non-reparse C scratch directory for both outputs."""
    output = Path(output)
    require(output.is_absolute() and output.drive.lower() == 'c:', 'Absolute C scratch output required')
    require(output.name not in ('', '.', '..') and output.suffix == '.json', 'JSON output required')
    require(output.parent.is_dir(), 'Existing scratch output directory required')
    for p in (output.parent, *output.parent.parents):
        info = p.lstat()
        require(not p.is_symlink() and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, 'Reparse path refused: ' + str(p))
    require(output.parent.resolve().is_relative_to(SCRATCH.resolve()), 'Output escapes workspace C scratch')
    require(output.parent.resolve() != SCRATCH.resolve(), 'Run-specific scratch directory required')
    sidecar = output.with_name(output.name + '.failure.json')
    require(not output.exists() and not sidecar.exists() and not output.is_symlink() and not sidecar.is_symlink(), 'Create-new output/sidecar required')
    return sidecar

def json_copy(value, budget, depth=0):
    require(depth <= 40, 'Failure evidence nesting exceeded')
    budget[0] += 1
    require(budget[0] <= MAX_ITEMS, 'Failure evidence item bound exceeded')
    if value is None or type(value) in (bool, int):
        return value
    if type(value) is float:
        require(math.isfinite(value), 'Nonfinite evidence value')
        return value
    if type(value) is str:
        require(len(value) <= 65536, 'Failure evidence string exceeded')
        return value
    if type(value) is Path or isinstance(value, Path):
        return str(value)
    if type(value) in (tuple, list):
        return [json_copy(v, budget, depth + 1) for v in value]
    if type(value) is dict:
        require(all(type(k) is str for k in value), 'Nonstring diagnostic dictionary key')
        return {k: json_copy(v, budget, depth + 1) for k, v in value.items()}
    raise ValueError('Non-JSON local type refused: ' + type(value).__name__)

def clock_comparison(clocks):
    if not clocks:
        return {'measured': False}
    base = clocks[0]
    rows = []
    for i, c in enumerate(clocks):
        fields = sorted((set(base) | set(c)) - {'client_frame'})
        rows.append({'observation': i, 'changed_cursor_fields': [k for k in fields if base.get(k) != c.get(k)],
                     'frame_changed': c.get('client_frame') != base.get('client_frame')})
    return {'measured': True, 'scope': 'label only; original guard unchanged', 'cursor_excludes_only': ['client_frame'], 'versus_first': rows}

def failure_evidence(error, kind, output, argv):
    pins = verify(kind)
    allowed_files = {str(Path(p).resolve()) for p in pins}
    budget = [0]
    frames = []
    tb = error.__traceback__
    while tb is not None:
        frame = tb.tb_frame
        filename = str(Path(frame.f_code.co_filename).resolve())
        name = frame.f_code.co_name
        if filename in allowed_files and name in ALLOWED:
            values = {}
            errors = {}
            for key in ALLOWED[name]:
                if key in frame.f_locals:
                    try:
                        values[key] = json_copy(frame.f_locals[key], budget)
                    except Exception as ex:
                        errors[key] = {'type': type(ex).__name__, 'message': str(ex)}
            rows = {'file': filename, 'function': name, 'line': tb.tb_lineno, 'existing_locals': values, 'local_retention_errors': errors}
            if 'clocks' in values:
                rows['clock_comparison'] = clock_comparison(values['clocks'])
            frames.append(rows)
        tb = tb.tb_next
    return {
        'schema': 'owned-world-failure-evidence.14188.v1', 'reader_kind': kind,
        'original_output': str(output), 'argv': argv, 'source_pins': pins,
        'wrapper': {'path': str(Path(__file__)), 'sha256': sha(__file__)},
        'failure': {'type': type(error).__name__, 'message': str(error), 'traceback': ''.join(traceback.format_exception(error))},
        'frames': frames, 'pass': False, 'measurement_unadmitted': True, 'acceptance': False,
        'initial_owner_evidence_only': True, 'final_owner_revalidation_completed': False,
        'additional_process_reads': 0, 'field_waivers': 0, 'retries': 0,
        'raw_frames_preserved_in_clock_dicts': True, 'success_output_written': False,
    }

def save_failure(sidecar, evidence):
    # Serialize completely before opening, so serialization failures leave no file.
    data = (json.dumps(evidence, indent=2, allow_nan=False) + '\n').encode('utf-8')
    require(len(data) <= MAX_BYTES, 'Failure evidence byte bound exceeded')
    # Revalidate path immediately before the exclusive write; never overwrite.
    require(safe_output(Path(evidence['original_output'])) == sidecar, 'Sidecar path changed')
    with sidecar.open('xb') as f:
        f.write(data)

def invoke(module, kind, argv, output):
    pins = verify(kind)
    require(Path(module.__file__).resolve() == READERS[kind][0].resolve(), 'Foreign reader module')
    sidecar = safe_output(output)
    original_argv = sys.argv
    try:
        sys.argv = [str(READERS[kind][0]), *argv]
        try:
            module.main()
        except Exception as original:
            try:
                save_failure(sidecar, failure_evidence(original, kind, output, argv))
            except Exception as diagnostic_error:
                print('Failure-evidence retention error: ' + type(diagnostic_error).__name__ + ': ' + str(diagnostic_error), file=sys.stderr)
            raise
    finally:
        sys.argv = original_argv

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reader', choices=tuple(READERS), required=True)
    args, rest = p.parse_known_args()
    output_parser = argparse.ArgumentParser(add_help=False)
    output_parser.add_argument('--output', type=Path, required=True)
    out, _ = output_parser.parse_known_args(rest)
    safe_output(out.output)
    verify(args.reader)
    path = READERS[args.reader][0]
    spec = importlib.util.spec_from_file_location('frozen_world_failure_reader_' + args.reader, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    invoke(module, args.reader, rest, out.output)

if __name__ == '__main__':
    main()
