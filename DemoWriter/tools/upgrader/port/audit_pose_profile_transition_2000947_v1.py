"""Compare retained 2000946 pose evidence with installed 2000947 bytes.

This is static triage, not native admission. No executable image is loaded and
no original profile, frozen schedule or historical receipt is rewritten.
"""
import argparse
import json
from pathlib import Path

from .port_client_static import Image, schema_named
from ..current_capture_2000938 import destination_dockcase_v1 as io


ROLES = {
    'client.dll': 'csgo/bin/win64/client.dll',
    'server.dll': 'csgo/bin/win64/server.dll',
    'engine2.dll': 'bin/win64/engine2.dll',
    'animationsystem.dll': 'bin/win64/animationsystem.dll',
    'cs2.exe': 'bin/win64/cs2.exe',
    'steam.inf': 'csgo/steam.inf',
}


def span_record(value, inherited=None):
    """Yield exact stored byte witnesses with an explicit module association."""
    if isinstance(value, list):
        for index, child in enumerate(value):
            for path, module, start, raw in span_record(child, inherited):
                yield f'[{index}]'+path, module, start, raw
    elif isinstance(value, dict):
        own = [value[k] for k in ('client', 'module', 'engine', 'server')
               if isinstance(value.get(k), dict) and
               Path(value[k].get('path', '')).name.lower() in ROLES]
        module = own[0] if len(own) == 1 else inherited if not own else None
        if isinstance(value.get('rva'), (int, str)) and isinstance(value.get('bytes'), str):
            raw = bytes.fromhex(value['bytes'])
            start = int(value['rva'], 0) if isinstance(value['rva'], str) else value['rva']
            io.require(raw and 0 <= start < 0x10000000, 'Bounded nonempty static span required')
            yield '', module, start, raw
        for key, child in value.items():
            if isinstance(child, (dict, list)):
                for path, mod, start, raw in span_record(child, module):
                    yield '.'+key+path, mod, start, raw


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--failed-observation', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase transition report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    observation_ref, observation = io.document(args.failed_observation)
    io.require(observation['state'] == 'failed' and
               observation['failures'] == ['Installed current module/version changed'] and
               observation['owned_process_closed'] is True,
               'Closed build-identity refusal required')
    inventory = {role: io.pin(io.GAME/relative) for role, relative in ROLES.items()}
    identity = dict(line.split('=', 1) for line in (io.GAME/'csgo/steam.inf').read_text(encoding='utf8').splitlines() if '=' in line)
    io.require(identity['ClientVersion'] == identity['ServerVersion'] == '2000947',
               'Exact installed target 2000947 required')
    images = {}
    def image(role):
        if role not in images:
            images[role] = Image(inventory[role]['path'], inventory[role]['sha256'])
        return images[role]
    profiles = []
    for ref in observation['adapter_sources']:
        path = Path(ref['path'])
        if path.suffix.lower() == '.json' and path.parent == Path(__file__).parents[1]/'profiles':
            io.require(io.pin(path) == ref, 'Retained profile changed')
            profiles.append((ref, json.loads(path.read_text(encoding='utf8'))))
    io.require(profiles, 'Declared adapter profiles required')
    spans = []
    for ref, profile in profiles:
        for location, module, start, expected in span_record(profile):
            if module is None:
                spans.append(dict(profile=ref, location=location, rva=hex(start), bytes=len(expected),
                                  status='unassigned_module'))
                continue
            role = Path(module['path']).name.lower()
            actual = image(role).read(start, len(expected))
            spans.append(dict(profile=ref, location=location, previous_module=module,
                current_module=inventory[role], rva=hex(start), bytes=len(expected),
                status='same' if actual == expected else 'changed',
                expected_hex=None if actual == expected else expected.hex(),
                current_hex=None if actual == expected else actual.hex()))
    old_ref, old = io.document(io.SCRATCH/'readonly-pose-candidates-2000946-v1.json')
    schemas = []
    for cls, previous in old['schemas'].items():
        current = schema_named(image('client.dll'), cls)
        current_fields = {row['name']: row for row in current['fields']}
        for field in previous['fields']:
            found = current_fields.get(field['name'])
            schemas.append(dict(owner=cls, field=field['name'], previous_offset=field['offset'],
                current_offset=None if found is None else found['offset'],
                previous_record_rva=field['field_record_rva'],
                current_record_rva=None if found is None else found['field_record_rva'],
                status='missing' if found is None else 'same' if found['offset'] == field['offset'] else 'changed'))
    io.require(all(io.pin(ref['path']) == ref for ref in inventory.values()) and
               io.pin(observation_ref['path']) == observation_ref and
               all(io.pin(ref['path']) == ref for ref, _ in profiles), 'Static input changed during audit')
    report = dict(schema='pose-profile-static-triage.2000947.v1', producer=io.pin(__file__),
        observation=observation_ref, previous_pose_profile=old_ref, identity=identity,
        installed_modules=inventory, retained_profiles=[ref for ref, _ in profiles],
        spans=spans, named_schema_fields=schemas,
        span_counts={key: sum(row['status'] == key for row in spans) for key in ('same', 'changed', 'unassigned_module')},
        field_counts={key: sum(row['status'] == key for row in schemas) for key in ('same', 'changed', 'missing')},
        native_execution=False, process_memory_reads=0, process_memory_writes=0, frames_saved=0,
        capture_admitted=False, conversion_qualified=False, promoted=False,
        limitations='Only retained byte spans at previous RVAs and named schema offsets are checked. '
        'Overlapping spans are counted separately. Matching spans do not prove all function bodies, '
        'vtables, data globals, resources, ABI or native semantics. Versioned port and native controls remain required.')
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), span_counts=report['span_counts'], field_counts=report['field_counts'])))


if __name__ == '__main__':
    main()
