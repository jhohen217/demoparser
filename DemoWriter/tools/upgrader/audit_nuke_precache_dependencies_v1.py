"""Trace r22's manifest warnings through installed Nuke and game archives."""

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path
import re
import struct

from replace_resource_manifest_paths import manifest_inventory

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.validate_native_playback_2000947_v1 import passed
from .demo_file_io_v1 import pin_demo, read_demo
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


WARNING = re.compile(r'Failed loading resource "([^"\r\n]+)"')
ARCHIVES = {
    'map': 'csgo/maps/de_nuke.vpk',
    'game': 'csgo/pak01_dir.vpk',
    'core': 'core/pak01_dir.vpk',
    'low_violence': 'csgo_lv/pak01_dir.vpk',
}


def compiled(name):
    return name if name.endswith('_c') else name + '_c'


def external_references(raw):
    """Read all RERL names from a CRC-checked compiled resource."""
    if len(raw) < 16:
        raise ValueError('Truncated resource header')
    size, version, _, delta, count = struct.unpack_from('<IHHII', raw)
    table = 8 + delta
    if version != 12 or not 16 <= table <= size <= len(raw) or count > (size-table)//12:
        raise ValueError('Unsupported resource block table')
    refs = set()
    for at in range(table, table+12*count, 12):
        tag, delta, length = struct.unpack_from('<4sII', raw, at)
        if tag != b'RERL':
            continue
        start = at+4+delta
        if not 8 <= length <= size-start:
            raise ValueError('Invalid external-reference block')
        array, count = struct.unpack_from('<II', raw, start)
        if not 8 <= array <= length or count > (length-array)//16:
            raise ValueError('Invalid external-reference array')
        for entry in range(start+array, start+array+16*count, 16):
            offset, = struct.unpack_from('<q', raw, entry+8)
            name = entry+8+offset
            if not start <= name < start+length:
                raise ValueError('Invalid external-reference name offset')
            end = raw.find(b'\0', name, start+length)
            if end == -1 or end == name:
                raise ValueError('Invalid external-reference name')
            refs.add(compiled(raw[name:end].decode('utf8')))
    return refs


def directory(path):
    io.ordinary_path(path, (io.GAME, io.SCRATCH))
    with path.open('rb') as stream:
        header = stream.read(28)
        length, = struct.unpack_from('<I', header, 8)
        io.require(0 < length <= 32*1024**2, 'Bounded VPK directory required')
        data = header + stream.read(length)
    entries, start = vpk_entries(data)
    return dict(path=str(path), tree_bytes=start, tree_sha256=hashlib.sha256(data).hexdigest().upper(),
                entries=len(entries)), (path, start, entries)


def dependency_census(roots, archives, targets):
    """Visit each archive copy of each reachable path, including mount collisions."""
    checked = set()
    queue = deque(sorted(roots))
    incoming = defaultdict(set)
    counts = Counter()
    missing = set()
    errors = {}
    while queue:
        resource = queue.popleft()
        if resource in checked:
            continue
        checked.add(resource)
        locations = [(key, path, start, index[resource])
                     for key, (path, start, index) in archives.items() if resource in index]
        if not locations:
            missing.add(resource)
            continue
        for key, path, start, entry in locations:
            try:
                raw, _ = read_vpk_entry(path, start, entry)
                refs = external_references(raw)
            except ValueError as exc:
                errors[key+'/'+resource] = str(exc)
                continue
            counts[key] += 1
            for ref in refs & targets:
                incoming[ref].add(key+'/'+resource)
            queue.extend(sorted(refs-checked))
    return dict(root_count=len(roots), distinct_visited=len(checked),
                crc_and_rerl_checked=dict(counts), missing_in_four_indices=sorted(missing),
                unresolved_payloads=errors,
                warned_reference_parents={p: sorted(incoming[p]) for p in sorted(targets)})


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'playback', 'warning-controls', 'historical-vpk', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    demo = pin_demo(args.demo)
    play_ref, playback = io.document(args.playback)
    control_ref, controls = io.document(args.warning_controls)
    seeks = [seek['target'] for seek in playback['seeks']]
    io.require(playback['source_sha256'] == demo['sha256'] and playback['natural_timescale'] == 1
               and seeks and passed(playback, seeks), 'Exact candidate full current traversal required')
    netcon = args.playback.with_name('netcon.private.log')
    log_ref, log_bytes = io.opened(netcon, 2*1024**2, keep=True)
    warnings = defaultdict(list)
    for n, line in enumerate(log_bytes.decode('utf8').splitlines(), 1):
        for path in WARNING.findall(line):
            warnings[path].append(n)
    common = set(controls['common_in_all_genuine_controls'])
    converted = set(controls['only_observed_in_restored_demo_manifest'])
    io.require(set(warnings) == common | converted and not common & converted,
               'Warned paths disagree with the genuine-control comparison')
    manifests = manifest_inventory(read_demo(args.demo))
    locations = defaultdict(list)
    for record in manifests:
        frame = {key: value for key, value in record.items() if key != 'paths'}
        for ordinal, path in enumerate(record['paths']):
            locations[compiled(path)].append(dict(frame, ordinal=ordinal))
    io.require(set(locations) & warnings.keys() == converted
               and all(len(locations[p]) == 1 for p in converted),
               'Every converted-only request must have one physical registration')
    refs, archives = {}, {}
    for key, path in ARCHIVES.items():
        refs[key], archives[key] = directory(io.GAME/path)
    historical_ref, (_, _, historical) = directory(args.historical_vpk)
    roots = set(locations) | set(archives['map'][2])
    census = dependency_census(roots, archives, set(warnings))
    rows = [
        dict(path=path, log_lines=warnings[path], shared_with_genuine=path in common,
             manifest_locations=locations[path], present_in=[key for key, (_, _, index) in archives.items()
                                                            if path in index],
             present_in_historical=path in historical)
        for path in sorted(warnings)
    ]
    io.require(all(directory(io.GAME/path)[0] == refs[key] for key, path in ARCHIVES.items())
               and directory(args.historical_vpk)[0] == historical_ref, 'Archive index changed')
    io.require(pin_demo(args.demo) == demo and all(io.pin(r['path']) == r for r in
                                                  (play_ref, control_ref, log_ref)), 'Audit input changed')
    report = dict(schema='nuke-manifest-resource-dependency-audit.v1', producer=io.pin(__file__),
                  demo=demo, playback=play_ref, previous_control_comparison=control_ref,
                  log=log_ref, installed_indices=refs, historical_index=historical_ref,
                  warning_rows=rows, dependency_census=census, registrations_changed=False,
                  runtime_lookup_and_dynamic_events_checked=False, renderer_lighting_qualified=False,
                  conversion_qualified=False)
    with args.out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), warnings=len(rows), shared=len(common),
                          visited=census['distinct_visited'], checked=census['crc_and_rerl_checked'],
                          unresolved_payloads=len(census['unresolved_payloads']),
                          warned_reference_parents={p: v for p, v in
                                                    census['warned_reference_parents'].items() if v})))


if __name__ == '__main__':
    main()
