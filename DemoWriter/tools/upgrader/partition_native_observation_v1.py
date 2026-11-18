"""Stream native observations into bounded, losslessly verified window groups.

The original collector receipt remains authoritative. Projections explicitly
identify their producer and parent; no samples or per-window errors are cut.
The existing small-document and 32 MiB numeric readers keep their limits.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io

MAX_VALUE_CHARS = 8 * 1024**2
MAX_PIECE_BYTES = 24 * 1024**2


def finite_float(text):
    value = float(text)
    io.require(math.isfinite(value), 'Finite streaming JSON numbers required')
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode('utf8')).hexdigest().upper()


class Stream:
    def __init__(self, handle):
        self.handle, self.buffer, self.eof = handle, '', False
        self.decoder = json.JSONDecoder(object_pairs_hook=io.unique_pairs,
            parse_float=finite_float,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))

    def more(self):
        block = self.handle.read(65536)
        self.eof = not block
        self.buffer += block
        io.require(len(self.buffer) <= MAX_VALUE_CHARS, 'Streaming JSON value exceeds 8 MiB')

    def peek(self):
        self.buffer = self.buffer.lstrip()
        while not self.buffer and not self.eof:
            self.more()
            self.buffer = self.buffer.lstrip()
        return self.buffer[:1]

    def take(self, expected):
        io.require(self.peek() == expected, 'Unexpected streaming JSON structure: ' + expected)
        self.buffer = self.buffer[1:]

    def value(self, delimiters):
        self.peek()
        while True:
            try:
                value, end = self.decoder.raw_decode(self.buffer)
                suffix = self.buffer[end:].lstrip()
                if suffix and suffix[0] in delimiters:
                    self.buffer = self.buffer[end:]
                    return value
            except json.JSONDecodeError:
                pass
            io.require(not self.eof, 'Incomplete or invalid streaming JSON value')
            self.more()


def parts(path):
    """Yield one complete window at a time, followed by the remaining metadata."""
    with Path(path).open('r', encoding='utf8') as handle:
        stream = Stream(handle)
        stream.take('{')
        metadata, seen, count = {}, set(), 0
        while stream.peek() != '}':
            key = stream.value(':')
            io.require(isinstance(key, str) and key not in seen, 'Unique root JSON keys required')
            seen.add(key)
            stream.take(':')
            if key == 'running_windows':
                stream.take('[')
                while stream.peek() != ']':
                    window = stream.value(',]')
                    io.require(isinstance(window, dict), 'Native window object required')
                    yield 'window', count, window
                    count += 1
                    if stream.peek() != ',':
                        break
                    stream.take(',')
                    io.require(stream.peek() != ']', 'Trailing window comma refused')
                stream.take(']')
            else:
                metadata[key] = stream.value(',}')
            if stream.peek() != ',':
                break
            stream.take(',')
            io.require(stream.peek() != '}', 'Trailing root comma refused')
        stream.take('}')
        io.require(not stream.peek() and 'running_windows' in seen and count,
                   'Complete native root and windows required')
        yield 'metadata', count, metadata


def metadata_for(metadata, windows):
    result = dict(metadata)
    targets = [w['requested_tick'] for w in windows]
    result['samples'] = [s for s in metadata['samples'] if s['requested_tick'] in targets]
    io.require([s['requested_tick'] for s in result['samples']] == targets,
               'Every selected paused sample, including errors, required')
    return result


def verify(ref, native):
    projection = native.get('observation_projection')
    if projection is None:
        return None
    mr, manifest = io.document(projection['manifest_path'])
    io.require(manifest['schema'] == 'native-observation-window-partition.v1'
               and manifest['producer'] == projection['producer'] == io.pin(__file__)
               and manifest['parent'] == projection['parent']
               and io.pin(manifest['parent']['path']) == manifest['parent'],
               'Exact immutable native parent and partition producer required')
    entries = [e for e in manifest['pieces'] if e['observation'] == ref]
    io.require(len(entries) == 1 and entries[0]['indices'] == projection['indices'],
               'Exact declared observation partition required')
    indices = [i for e in manifest['pieces'] for i in e['indices']]
    io.require(indices == list(range(len(manifest['windows']))), 'All parent windows must be partitioned once')
    chosen = dict(zip(projection['indices'], native['running_windows']))
    io.require(len(chosen) == len(native['running_windows']) == len(projection['indices']),
               'Complete unique projected windows required')
    counts = []
    for kind, index, value in parts(manifest['parent']['path']):
        if kind == 'window':
            witness = dict(index=index, requested_tick=value['requested_tick'],
                           rows=len(value['rows']), content_sha256=digest(value))
            io.require(witness == manifest['windows'][index], 'Native parent window changed')
            if index in chosen:
                io.require(digest(chosen[index]) == witness['content_sha256'], 'Projected native data changed')
            counts.append(witness['rows'])
        else:
            io.require(index == len(manifest['windows']) and digest(value) == manifest['metadata_sha256'],
                       'Exact whole native metadata required')
            expected = metadata_for(value, native['running_windows'])
            actual = {k: v for k, v in native.items() if k not in ('running_windows', 'observation_projection')}
            io.require(actual == expected, 'Projected metadata or paused errors changed')
    io.require(sum(counts) == manifest['accepted_frames']
               and io.pin(manifest['parent']['path']) == manifest['parent'], 'Native parent conservation failed')
    return mr


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--observation', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    parent = io.pin(args.observation)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase partition directory required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    args.out.mkdir()
    windows, refs, metadata = [], [], None
    for kind, index, value in parts(args.observation):
        if kind == 'window':
            path = args.out / ('window-' + str(index) + '.json')
            raw = json.dumps(value, separators=(',', ':'), allow_nan=False).encode('utf8')
            with path.open('xb') as handle:
                handle.write(raw)
            refs.append(path)
            windows.append(dict(index=index, requested_tick=value['requested_tick'],
                                rows=len(value['rows']), content_sha256=digest(value)))
        else:
            metadata = value
    io.require(metadata['state'] == 'observations_collected' and not metadata['failures']
               and metadata['owned_process_closed'] and metadata['process_exit_code'] == 0
               and len(metadata['samples']) == len(windows), 'Complete closed native observation required')
    manifest_path = args.out / 'manifest.json'
    manifest = dict(schema='native-observation-window-partition.v1', producer=io.pin(__file__),
                    parent=parent, metadata_sha256=digest(metadata), windows=windows,
                    accepted_frames=sum(w['rows'] for w in windows), pieces=[],
                    rows_filtered=False, existing_reader_limits_changed=False)
    # Three windows per piece keeps both allocations and numeric documents bounded.
    for start in range(0, len(windows), 3):
        selected = [json.loads(p.read_text(encoding='utf8')) for p in refs[start:start+3]]
        result = metadata_for(metadata, selected)
        result['running_windows'] = selected
        indices = list(range(start, start+len(selected)))
        result['observation_projection'] = dict(producer=manifest['producer'], parent=parent,
                                               manifest_path=str(manifest_path), indices=indices)
        raw = (json.dumps(result, indent=2, allow_nan=False)+'\n').encode('utf8')
        io.require(len(raw) <= MAX_PIECE_BYTES, 'Projected document exceeds 24 MiB')
        path = args.out / ('part-' + str(start//3) + '.json')
        with path.open('xb') as handle:
            handle.write(raw)
        manifest['pieces'].append(dict(observation=io.pin(path), indices=indices))
    io.require(io.pin(args.observation) == parent, 'Native parent changed during partition')
    with manifest_path.open('x', encoding='utf8', newline='') as handle:
        json.dump(manifest, handle, indent=2)
        handle.write('\n')
    for entry in manifest['pieces']:
        from .numeric_report_io_v1 import document
        ref, projected = document(entry['observation']['path'])
        verify(ref, projected)
    # The scratch window objects are redundant after exact verified projections.
    import os
    import subprocess
    for path in refs:
        io.ordinary_path(path, (args.out,))
        subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                        'Remove-Item -LiteralPath $env:PARTITION_WINDOW -ErrorAction Stop'],
                       env={**os.environ, 'PARTITION_WINDOW': str(path)}, check=True, capture_output=True)
    print(json.dumps(dict(manifest=io.pin(manifest_path), frames=manifest['accepted_frames'],
                          pieces=len(manifest['pieces']), all_rows_retained=True)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
