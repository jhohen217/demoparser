"""Compare ordinary resident weapon state across exact lifetimes by serializer name."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import subprocess

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .restore_movement_render_gate_v1 import reviewed_tools
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups


def named_fields(schema_tool, demo, class_name):
    data = subprocess.check_output([schema_tool['path'], 'class-paths', demo['path'], '--class', class_name],
                                   timeout=90, encoding='utf8')
    paths = {}
    occurrences = defaultdict(list)
    for line in data.splitlines():
        name, path = line.split('\t')
        key = tuple(json.loads(path))
        io.require(key not in paths, 'Serializer path is ambiguous')
        paths[key] = name
        if not name.startswith('<'):
            occurrences[name].append(key)
    for name, keys in occurrences.items():
        if len(keys) > 1:
            io.require(len({key[:-1] for key in keys}) == 1, f'Ambiguous serializer name {name}')
            for key in keys:
                paths[key] = f'{name}[{key[-1]}]'
    io.require(bool(paths), 'Empty weapon serializer')
    return paths


def audit(lifetime_path, edge, directory, label, tools):
    lifetime, report = document(lifetime_path)
    demo = report['demo']
    io.require(pin_demo(demo['path']) == demo, 'Weapon lifetime refers to different demo bytes')
    actor = tuple(report['identity'])
    creates = [row for row in report['creates'] if row['frame_command'] == 7 and not row['identity_conflict']]
    io.require(len(creates) == 1 and tuple(creates[0][key] for key in ('entity', 'class_id', 'serial')) == actor,
               'One ordinary creation of the exact weapon generation required')
    created = creates[0]['tick']
    class_name = creates[0]['raw_decoder_class_name']
    io.require(created < edge - 1 and class_name, 'Equip must follow creation')
    ticks = dict(create=created, inactive=edge-1, equip=edge, early=edge+2, later=edge+8)
    names = {tick: name for name, tick in ticks.items()}
    paths = named_fields(tools['schema'], demo, class_name)
    values = {name: {} for name in ticks}
    unnamed = {name: 0 for name in ticks}
    query = directory / f'{label}-queries.jsonl'
    with query.open('x', encoding='utf8') as stream:
        write_query_groups(stream, (dict(tick=tick, entity_id=actor[0], class_id=actor[1], serial=actor[2],
                                        field_paths=[]) for tick in ticks.values()))
    seen = set()
    try:
        command = [tools['resident']['path'], '--packet-roles', demo['path'], query]
        with closing(run(command, directory / f'{label}-reader.log', timeout=240, decode=read_json_lines)) as rows:
            for row in rows:
                role = names[row['tick']]
                path = tuple(row['field_path'])
                io.require(row['packet_role'] == 'ordinary' and (row['entity_id'], row['class_id'], row['serial']) == actor
                           and (role, path) not in seen, 'Unexpected weapon generation, packet or field repetition')
                seen.add((role, path))
                name = paths.get(path, '<unnamed>')
                if name.startswith('<'):
                    unnamed[role] += 1
                    continue
                io.require(name not in values[role], f'Ambiguous named field {name}')
                values[role][name] = row['value']
    finally:
        retire(query, directory)
    io.require(all(values.values()) and pin_demo(demo['path']) == demo and io.pin(lifetime['path']) == lifetime,
               'Incomplete or changed sender evidence')
    return dict(demo=demo, lifetime=lifetime, class_name=class_name, ticks=ticks,
                declared={name for name in paths.values() if not name.startswith('<')}, values=values, unnamed=unnamed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for role in ('converted', 'control'):
        parser.add_argument(f'--{role}-lifetime', type=Path, required=True)
        parser.add_argument(f'--{role}-equip', type=int, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    directory = fresh_directory(args.out)
    tools = reviewed_tools()
    directory.mkdir()
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(audit, args.converted_lifetime, args.converted_equip, directory, 'converted', tools)
        control = audit(args.control_lifetime, args.control_equip, directory, 'control', tools)
        converted = pending.result()
    io.require(converted['class_name'] == control['class_name'] and all(io.pin(tool['path']) == tool for tool in tools.values()),
               'Comparison requires one class name and unchanged tools')
    compare = {}
    for role, left in converted['values'].items():
        right = control['values'][role]
        compare[role] = dict(matching=sum(left[key] == right[key] for key in left.keys() & right.keys()),
                             converted_named=len(left), control_named=len(right),
                             differences={key: [left.get(key), right.get(key)] for key in sorted(left.keys() | right.keys())
                                          if left.get(key) != right.get(key)})
    receipt = dict(schema='weapon-sender-state-comparison.v1', tools=tools, producer=io.pin(__file__),
                   converted_only_fields=sorted(converted['declared']-control['declared']),
                   control_only_fields=sorted(control['declared']-converted['declared']), comparisons=compare)
    for label, evidence in (('converted', converted), ('control', control)):
        receipt[label] = {key: evidence[key] for key in ('demo', 'lifetime', 'class_name', 'ticks', 'unnamed')}
    print(dump(directory / 'result.json', receipt))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
