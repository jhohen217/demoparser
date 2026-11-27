"""Derive missing weapon baseline model repairs from the original recording."""

import argparse
from collections import defaultdict
from pathlib import Path
import struct

from tools import replace_instancebaseline as wire
from tools.inventory_animated_assets import class_names
from tools.source2_resource_id import resource_id

from .build_awp_subclass_trial_2000947_v1 import store
from .build_static_weapon_baseline_model_trial_v1 import inspect_baseline
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, pin_large_file, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import demo_header, legacy_build, recorded_map
from .repair_nuke_class_model_baselines_v1 import startup
from .weapon_model_resources_v1 import vpk_entries


def archive_names(path):
    with path.open('rb') as stream:
        header = stream.read(28)
        tree_size, = struct.unpack_from('<I', header, 8)
        io.require(0 < tree_size <= 16*1024**2, 'Bounded VPK directory required')
        return vpk_entries(header+stream.read(tree_size))[0]


def route_models(original_rows, converted_rows, installed):
    originals = {(r['class_name'], r['field']): r for r in original_rows}
    io.require(len(originals) == len(original_rows), 'Ambiguous original model slot')
    mappings = []
    for row in converted_rows:
        before = row['id']
        if before == 0 or before in installed:
            continue
        source = originals.get((row['class_name'], row['field']))
        io.require(source is not None, 'Missing original class model for '+row['class_name'])
        paths = installed.get(source['id'], ())
        io.require(len(paths) == 1, 'Original class model is absent or ambiguous in installed resources')
        path, = paths
        io.require(path.startswith('weapons/') and path.endswith('.vmdl_c'),
                   'Unresolved model requires a non-weapon resource rule: '+path)
        mappings.append(dict(class_name=row['class_name'], old=before, source=source['id'],
                             installed_model=path, converted_baseline_key=row['key'],
                             source_baseline_key=source['key'], before_path=row['path'],
                             source_path=source['path']))
    io.require(len({r['converted_baseline_key'] for r in mappings}) == len(mappings),
               'More than one missing model in the same baseline')
    return mappings


def file_header(data):
    for _, command, _, payload, _ in wire.frames(data):
        if command & ~64 == 1:
            return bytes(wire.cramjam.snappy.decompress_raw(payload)) if command & 64 else payload
    raise ValueError('Demo header required')


def model_rows(data, out, tool, label):
    prefix, snapshot = startup(data)
    names = class_names(prefix)
    schema = out/(label+'-schema-prefix.dem')
    with schema.open('xb') as stream:
        stream.write(prefix)
    input_path = out/'baseline-in.bin'
    rows = []
    for key, value in snapshot.items():
        cid = int(key.split(b':')[0])
        input_path.write_bytes(value)
        for field in inspect_baseline(tool, schema, input_path, cid):
            name, decoded = field['name'], field['value']
            if name.endswith('.m_hModel') and decoded.startswith('U64(') and decoded.endswith(')'):
                rows.append(dict(key=key.decode('ascii'), class_name=names[cid], field=name,
                                 id=int(decoded[4:-1]), path=field['path']))
    return rows


def derive(original, converted, out, fixture):
    original, converted = pin_demo(original), pin_demo(converted)
    source, parent = read_demo(original['path']), read_demo(converted['path'])
    header = demo_header(source)
    map_name = recorded_map(header)
    io.require(legacy_build(header) and recorded_map(demo_header(parent)) == map_name,
               'Original 14055/10231 source and converted demo on the same map required')
    directories = sorted(io.GAME.glob('*/pak01_dir.vpk'))
    map_path = io.GAME / 'csgo/maps' / (map_name + '.vpk')
    map_ref = pin_large_file(map_path, 2*1024**3, kind='map archive')
    archives = [*directories, Path(map_ref['path'])]
    archive_refs = [*[io.pin(path) for path in directories], map_ref]
    installed = defaultdict(set)
    for path in archives:
        for name in archive_names(path):
            if name.endswith('.vmdl_c'):
                installed[resource_id(name[:-2])].add(name)
    tool = io.pin(io.ROOT/'DemoWriter/target/release/restore-baseline.exe')
    original_rows = model_rows(source, out, tool['path'], 'original')
    converted_rows = model_rows(parent, out, tool['path'], 'converted')
    mappings = route_models(original_rows, converted_rows, installed)
    io.require(pin_demo(original['path']) == original and pin_demo(converted['path']) == converted
               and io.pin(tool['path']) == tool and pin_large_file(map_path, 2*1024**3, kind='map archive') == map_ref
               and [io.pin(path) for path in directories] == archive_refs[:-1], 'Route input changed')
    return dict(schema='nuke-original-class-baseline-model-routes.2000947.v1', producer=io.pin(__file__),
                archives=archive_refs, inspector=tool, routes=[
                    dict(fixture=fixture, parent=converted, source=original, mappings=mappings)],
                applied=False, native_qualified=False, promoted=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ('original', 'converted', 'out'):
        parser.add_argument('--'+arg, type=Path, required=True)
    parser.add_argument('--fixture', choices=('independent', 'r22'), required=True)
    args = parser.parse_args(argv)
    out = fresh_directory(args.out)
    out.mkdir()
    ref = store(out/'routes.json', derive(args.original, args.converted, out, args.fixture))
    print(ref)


if __name__ == '__main__':
    main()
