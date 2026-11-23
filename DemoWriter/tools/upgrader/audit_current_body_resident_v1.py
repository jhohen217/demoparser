"""Check emitted body vectors at exact packet roles and recorded weapon edges."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import gzip
import json
import mmap
from pathlib import Path

from .apply_bounded_timing_timeline_v1 import retire
from .audit_external_player_state_v1 import class_id
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import scalar
from .numeric_report_io_v1 import document
from .publish_current_body_timeline_v1 import CURRENT_AG2_MODE, body_paths
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups
from .task_resource_index_map_v2 import DEFAULT_PROFILE


def select_recipes(timeline, physical, step):
    explicit_labels = {row['label'] for row in physical['recipes']}
    selected = {}
    categories = Counter()
    for actor in timeline['actors']:
        pawn, serial = actor['pawn'], actor['serial']
        pinned = actor['timeline']
        io.require(io.pin(pinned['path']) == pinned, 'Compiled actor input changed')
        with gzip.open(pinned['path'], 'rt', encoding='utf8') as stream:
            frames = json.load(stream)
        previous_label, previous_held = None, None
        for index, row in enumerate(frames):
            label, held = row['label'], row['active_weapon']
            gap = previous_label is None or label != previous_label + 1
            switched = previous_held is not None and previous_held != held
            previous_label, previous_held = label, held
            if label in explicit_labels:
                continue
            if row['checkpoint_at_label'] or gap or switched or index % step == 0 or index == len(frames) - 1:
                phase = 'checkpoint' if row['checkpoint_at_label'] else 'ordinary'
                selected[label, pawn, phase] = serial, row
                categories['timeline'] += 1
                categories['weapon_edges'] += int(switched)
                categories['timeline_starts'] += int(gap)
    serials = {actor['pawn']: actor['serial'] for actor in timeline['actors']}
    for row in physical['recipes']:
        if row['status'] == 'translated':
            label, pawn, phase = row['label'], row['pawn'], row['packet_role']
            selected[label, pawn, phase] = serials[pawn], row
            categories['explicit_' + phase] += 1
    return selected, categories


def expected_fields(paths, graph, row):
    held = row['active_weapon']
    has_weapon = 0 < held < 0xffffffff
    topology, payload = bytes.fromhex(row['topology']), bytes.fromhex(row['payload'])
    slot = row['active_slot']
    fixed = dict(algorithm=CURRENT_AG2_MODE, graph=graph, primary=graph, linked=int(has_weapon),
                 slots=16, active=slot, version=row['recipe_version'], graph_iteration=row['graph_iteration'],
                 context_iteration=row['context_iteration'], payload=len(payload), link_names=1)
    fields = {paths[key]: value for key, value in fixed.items()}
    fields[(*paths['slots'], slot, 0)] = topology
    fields[(*paths['link_names'], 0)] = 'active_weapon'
    if has_weapon:
        fields[(*paths['linked'], 0)] = held
    fields.update({(*paths['payload'], index): byte for index, byte in enumerate(payload)})
    return fields


def decode(value):
    if value.startswith('Binary(') and value.endswith(')'):
        return bytes(json.loads(value[7:-1]))
    return scalar(value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--publication', type=Path, required=True)
    parser.add_argument('--reader', type=Path, required=True)
    parser.add_argument('--reader-sha256', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--sample-step', type=int, default=512)
    args = parser.parse_args(argv)
    io.require(args.sample_step > 0, 'Positive sample step required')
    fresh_directory(args.out)
    producer = io.pin(__file__)
    publication_ref, publication = document(args.publication)
    io.require(publication['schema'] == 'published-current-body-timeline.v1', 'Body publication receipt required')
    candidate = publication['candidate']
    reader = io.pin(args.reader)
    io.require(pin_demo(candidate['path']) == candidate and reader['sha256'] == args.reader_sha256.upper(),
               'Exact candidate and reader required')
    timeline_ref, timeline = document(publication['timeline']['path'])
    phase_ref, physical = document(publication['physical_checkpoint']['path'])
    io.require(timeline_ref == publication['timeline'] and phase_ref == publication['physical_checkpoint'],
               'Body publication inputs changed')
    with Path(candidate['path']).open('rb') as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data:
        paths = {key: tuple(path) for key, path in body_paths(data).items()}
        pawn_class = class_id(data, 'CCSPlayerPawn')
    profile_ref, profile = io.document(DEFAULT_PROFILE)
    graph = int(profile['graph_resource_id_hex'], 16)
    selected, categories = select_recipes(timeline, physical, args.sample_step)
    io.require(selected, 'No translated recipes selected')
    queries = defaultdict(set)
    expected = {}
    for (label, pawn, phase), (serial, recipe) in selected.items():
        fields = expected_fields(paths, graph, recipe)
        expected[label, pawn, phase] = serial, fields
        queries[label, pawn, serial].update(fields)
    del selected
    args.out.mkdir()
    query = args.out / 'query.jsonl'
    try:
        with query.open('x', encoding='utf8') as stream:
            write_query_groups(stream, (dict(tick=label, entity_id=pawn, serial=serial, class_id=pawn_class,
                                             field_paths=[list(path) for path in sorted(fields)])
                                       for (label, pawn, serial), fields in sorted(queries.items())))
        command = [reader['path'], '--packet-roles', candidate['path'], str(query)]
        checked = Counter()
        seen = set()
        with closing(run(command, args.out/'reader.log', timeout=1200, decode=read_json_lines)) as rows:
            for row in rows:
                key = row['tick'], row['entity_id'], row['packet_role']
                if key not in expected:
                    continue
                serial, fields = expected[key]
                path = tuple(row['field_path'])
                io.require((key, path) not in seen, f'Duplicate body field on {key} path {path}')
                seen.add((key, path))
                if path not in fields:
                    continue  # Shared-label query paths are the union of both physical copies.
                io.require(row['serial'] == serial and row['class_id'] == pawn_class,
                           f'Readback generation changed on {key}')
                wanted = fields.pop(path)
                actual = decode(row['value'])
                io.require(wanted == actual, f'Body field differs on {key} path {path}: {wanted!r} != {actual!r}')
                checked['fields'] += 1
        missing = [(key, len(fields)) for key, (_, fields) in expected.items() if fields]
        io.require(not missing, f'Missing body fields on {len(missing)} physical copies: {missing[:10]}')
    finally:
        retire(query, args.out)
    io.require(pin_demo(candidate['path']) == candidate and io.pin(args.reader) == reader
               and io.pin(__file__) == producer and io.pin(DEFAULT_PROFILE) == profile_ref,
               'Readback inputs changed')
    result = dict(schema='audited-current-body-resident.v1', publication=publication_ref, producer=producer,
                  reader=reader, graph_profile=profile_ref, candidate=candidate, sample_step=args.sample_step,
                  exact_recipes=len(expected), checked_fields=checked['fields'], categories=dict(categories),
                  frames_saved=0)
    (args.out/'result.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
