"""Restore first-person bodygroup choices from current-format samples and installed models."""

import argparse
from contextlib import closing
from collections import defaultdict
import hashlib
import json
import mmap
from pathlib import Path
import re
import subprocess

from .. import augment_ag2_schema as ag2
from ..augment_movement_schema import write_sendtable
from ..source2_resource_id import resource_id
from .apply_bounded_timing_timeline_v1 import check_envelope, retire, schedule_row
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000938.weapon_follower_schema_v1 import BODYGROUPS, bodygroup_paths, extend
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, legacy_build, read_header, recorded_map
from .extract_legacy_action_intents_v1 import serializer_paths
from .installed_item_models_v1 import item_models
from .numeric_report_io_v1 import document
from .restore_movement_render_gate_v1 import inspect, reviewed_tools
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups


ASSET_FIELDS = ('m_iItemDefinitionIndex', 'm_hModel', 'm_nFallbackPaintKit', 'm_MeshGroupMask')
ROLES = {'ordinary': 7, 'signon': 8, 'checkpoint': 13}
ABSENT = '<absent/default>'
MAX_CHOICES = 16
BULK_INSPECTOR = 'cargo-network-reader-v1/release/inspect-ordered-entity-creates.exe'
BULK_INSPECTOR_SHA256 = '720161B500CEF883A7FD051C8C8004592FBEF48AC2A9DA1CF5DFFB3EE2EC2E54'
VRF_CLI = 'DemoWriter/.scratch/upgrader-target/current-vrf238/bin/CLI/debug/Source2Viewer-CLI.exe'
VRF_CLI_SHA256 = '623897A0C2D7A53C370CF83C8AAD57FB541B98D481F2CDA6F597D12192124DB6'
LEGACY_MESH_MASK = 2
ALL_MESHES = (1 << 64) - 1


def installed_model_groups(paths, tools):
    tools['model_inspector'] = io.pin(io.ROOT / VRF_CLI)
    tools['model_archive'] = io.pin(io.GAME / 'csgo/pak01_dir.vpk')
    io.require(tools['model_inspector']['sha256'] == VRF_CLI_SHA256, 'Reviewed model inspector required')
    models = {}
    for path in sorted(set(paths)):
        io.require(re.fullmatch(r'weapons/models/(?:[a-z0-9_]+/)+[a-z0-9_]+\.vmdl', path),
                   'Expected an exact installed weapon model path')
        key = resource_id(path)
        io.require(key not in models, 'Weapon model resource ID collision')
        result = subprocess.run([tools['model_inspector']['path'], '-i', tools['model_archive']['path'],
                                 '-f', path + '_c', '-b', 'DATA'], capture_output=True, timeout=60, check=True)
        data = result.stdout.decode('utf8')
        fields = {name: match[1] for name in ('m_meshGroups', 'm_refMeshGroupMasks', 'm_nDefaultMeshGroupMask')
                  if (match := re.search(r'\b' + name + r'\s*=\s*(\[.*?\]|\d+)', data, re.S))}
        groups = re.findall(r'"([^"]+)"', fields.get('m_meshGroups', ''))
        masks = re.findall(r'\d+', fields.get('m_refMeshGroupMasks', ''))
        io.require(fields.keys() == {'m_meshGroups', 'm_refMeshGroupMasks', 'm_nDefaultMeshGroupMask'},
                   f'Missing installed mesh group fields for {path}')
        models[key] = dict(path=path, groups=groups, masks=sorted(map(int, masks)),
                           default=int(fields['m_nDefaultMeshGroupMask']),
                           data_sha256=hashlib.sha256(result.stdout).hexdigest().upper())
    return models


def authored_legacy_choices(states, calibration, models):
    return {key: (1,) for key, vector in states.values()
            if not vector and key and key not in calibration and key[-1] == LEGACY_MESH_MASK and key[2] in models
            and calibration.get((*key[:-1], 1)) == (0,)}


def economy_knife_choices(states, calibration, items):
    return {key: (0,) for key, vector in states.values()
            if not vector and key and key not in calibration and key[0] == 'CKnife'
            and key[1] in items and key[2:] == (items[key[1]], 0, ALL_MESHES)
            and any(calibration.get(('CKnife', carrier, *key[2:])) == (0,) for carrier in (42, 59))}


def selection(raw, *, sample):
    match = re.fullmatch(r'(C[A-Za-z0-9_]+):(\d+):(\d+)' + (r':(\d+)' if sample else ''), raw)
    if not match:
        raise argparse.ArgumentTypeError('Expected CLASS:ENTITY:SERIAL' + (':CREATE_TICK' if sample else ''))
    cls, entity, serial, *tick = match.groups()
    return cls, int(entity), int(serial), *map(int, tick)


def creates(tool, demo, selections, *, discover=(), exclusions=None, bulk_tool=None):
    wanted = defaultdict(set)
    for cls in discover:
        wanted[cls]
    for cls, entity, serial in selections:
        wanted[cls].add((entity, serial))
    cells = {}
    found = set()
    conflicted = set()
    if bulk_tool:
        report = inspect(bulk_tool, demo, *sorted(wanted))
        io.require(report['schema'] == 'ordered-entity-creates-classes-DATA.v1'
                   and set(report['class_names']) == wanted.keys(), 'Physical weapon create census required')
        records = ((row['raw_decoder_class_name'], row) for row in report['entries'])
    else:
        def class_records():
            for cls in wanted:
                report = inspect(tool, demo, '--class', cls)
                io.require(report['schema'] == 'ordered-entity-lifecycle-class-DATA.v1' and report['class_name'] == cls,
                           'Physical weapon lifecycle required')
                yield from ((cls, row) for row in report['entries'])
        records = class_records()
    for cls, row in records:
        identities = wanted[cls]
        entity, serial = row['entity'], row['serial']
        if (row['kind'] != 'create_or_reenter' or row['raw_decoder_class_name'] != cls
                or (identities and (entity, serial) not in identities)):
            continue
        identity = cls, entity, serial
        if row['identity_conflict'] or row['tick'] < 0 or row['frame_command'] not in ROLES.values():
            io.require(bool(discover), f'Unsupported or conflicting physical create for {identity}')
            conflicted.add(identity)
            exclusions.append(dict(identity=identity, frame=row['frame_ordinal'], tick=row['tick'],
                                   reason='unsupported or conflicting physical create'))
            continue
        cell = row['frame_ordinal'], row['frame_command'], row['tick'], (entity, row['class_id'], serial)
        if cell in cells:
            io.require(bool(discover), f'Repeated physical create for {identity}')
            conflicted.add(identity)
            exclusions.append(dict(identity=identity, frame=cell[0], tick=cell[2], reason='repeated physical create'))
        cells[cell] = cls
        found.add(identity)
    io.require(not selections or found == set(selections), 'Every selected weapon must have a physical create')
    if discover:
        query_groups = defaultdict(set)
        for (_, _, tick, actor), cls in cells.items():
            identity = cls, actor[0], actor[2]
            if identity not in conflicted:
                query_groups[tick, actor[0]].add(identity)
        for (tick, _), identities in sorted(query_groups.items()):
            if len(identities) > 1:
                conflicted.update(identities)
                exclusions.extend(dict(identity=identity, tick=tick, reason='same-tick entity index reuse')
                                  for identity in sorted(identities))
    return {cell: cls for cell, cls in cells.items() if (cls, cell[3][0], cell[3][2]) not in conflicted}


def fields_for(demo, tools, classes):
    source = Path(demo['path'])
    with source.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        flat = ag2.sendtable(data)[0]
        vectors = bodygroup_paths(flat, classes)
    assets = {}
    for cls in classes:
        paths = serializer_paths(tools['schema']['path'], source, cls, ASSET_FIELDS)
        assets[cls] = tuple(tuple(paths[name]) for name in ASSET_FIELDS)
    return flat, {cls: tuple(path) for cls, path in vectors.items()}, assets


def read_states(demo, reader, cells, assets, vectors, directory, name, *, allow_unknown_assets=False):
    if not cells:
        return {}
    grouped = defaultdict(dict)
    for (_, _, tick, actor), cls in cells.items():
        paths = list(assets[cls])
        if cls in vectors:
            base = vectors[cls]
            paths += [base, *((*base, i) for i in range(MAX_CHOICES + 1))]
        by_entity = grouped[tick]
        request = dict(tick=tick, entity_id=actor[0], class_id=actor[1], serial=actor[2], field_paths=paths)
        io.require(by_entity.get(actor[0], request) == request, 'Two weapon generations share one resident query label')
        by_entity[actor[0]] = request
    query = directory / f'{name}-queries.jsonl'
    with query.open('x', encoding='utf8') as stream:
        write_query_groups(stream, (request for tick in sorted(grouped) for request in grouped[tick].values()))
    values = defaultdict(dict)
    try:
        command = [reader['path'], '--packet-roles', demo['path'], query]
        with closing(run(command, directory / f'{name}-reader.log', timeout=300, decode=read_json_lines)) as rows:
            for row in rows:
                cell = (row['frame_index'], ROLES[row['packet_role']], row['tick'],
                        (row['entity_id'], row['class_id'], row['serial']))
                if cell in cells:
                    path = tuple(row['field_path'])
                    io.require(path not in values[cell], 'Duplicate resident packet field')
                    values[cell][path] = row['value']
    finally:
        retire(query, directory)
    result = {}
    for cell, cls in cells.items():
        fields = values[cell]
        io.require(all(path in fields for path in assets[cls]), 'Missing physical weapon creation readback')
        key = asset_key(cls, fields, assets[cls], allow_unknown=allow_unknown_assets)
        result[cell] = key, choices_at(fields, vectors[cls]) if cls in vectors else None
    return result


def asset_key(cls, fields, paths, *, allow_unknown=False):
    values = [fields[path] for path in paths]
    formats = (r'U32\(([1-9]\d*)\)', r'U64\(([1-9]\d*)\)', r'I32\((\d+)\)', r'U64\((\d+)\)')
    matches = [re.fullmatch(pattern, value) for pattern, value in zip(formats, values, strict=True)]
    if allow_unknown and not all(matches):
        return None
    io.require(all(matches), f'Explicit item, model, fallback paint and mesh values required for {cls}: {values}')
    return cls, *(int(match[1]) for match in matches)


def choices_at(fields, path):
    marker = fields[path]
    count = re.fullmatch(r'U32\((\d+)\)', marker)
    if marker == ABSENT:
        io.require(fields[(*path, 0)] == ABSENT, 'Absent vector has a resident element')
        return None
    io.require(count is not None and int(count[1]) <= MAX_CHOICES, 'Unsupported bodygroup vector width')
    length = int(count[1])
    io.require(fields[(*path, length)] == ABSENT, 'Bodygroup vector exceeds declared width')
    values = [re.fullmatch(r'I32\((-?\d+)\)', fields[(*path, i)]) for i in range(length)]
    io.require(all(values), 'Incomplete signed bodygroup choices')
    return tuple(int(value[1]) for value in values)


def plan_repairs(states, calibration, vectors):
    expected = {}
    changed_frames = {}
    physical_targets = set()
    for cell, (key, original) in states.items():
        expected[cell] = key, original
        if original:
            continue
        io.require(key in calibration, f'No matched control for {key}')
        selected = calibration[key]
        expected[cell] = key, selected
        frame, kind, tick, actor = cell
        physical_targets.add((tick, actor, key[0], selected))
        changed_frames[frame] = kind, tick
    writes = []
    for tick, actor, cls, selected in sorted(physical_targets):
        path = vectors[cls]
        writes.append(schedule_row(tick, (actor, path), ('u32', len(selected))))
        writes.extend(schedule_row(tick, (actor, (*path, i)), ('i32', value)) for i, value in enumerate(selected))
    return expected, changed_frames, writes


def discover_repairs(states, calibration):
    """Repair a discovered lifetime only when every missing copy has a matching control."""
    generations = defaultdict(list)
    for cell, (key, vector) in states.items():
        generations[cell[3]].append((cell, key, vector))
    selected = {}
    gaps = []
    for actor, cells in sorted(generations.items()):
        missing = [(cell, key) for cell, key, vector in cells if not vector]
        unsupported = [(cell[:3], key) for cell, key in missing if key not in calibration]
        if unsupported:
            gaps.append(dict(actor=actor, missing_copies=len(missing), unmatched=unsupported))
        elif missing:
            by_tick = defaultdict(set)
            for cell, key, vector in cells:
                by_tick[cell[2]].add(vector or calibration[key])
            conflicting = sorted(tick for tick, choices in by_tick.items() if len(choices) > 1)
            if conflicting:
                gaps.append(dict(actor=actor, missing_copies=len(missing), conflicting_create_ticks=conflicting))
                continue
            selected.update({cell: (key, vector) for cell, key, vector in cells})
    return selected, gaps


def build(source_path, receiver_path, control_sources, targets, directory, *, discover=False, legacy_models=(),
          economy_knives=(), calibration_receipt=None):
    directory = fresh_directory(directory)
    producer = io.pin(__file__)
    samples = [sample for _, selections in control_sources for sample in selections]
    io.require(bool(targets) != discover and len(set(targets)) == len(targets) <= 128
               and len(samples) <= 128 and len(control_sources) <= 32
               and all(selections and len(set(selections)) == len(selections) for _, selections in control_sources)
               and (not discover or samples), 'Select exact targets or discover using paired control samples')
    source, receiver = (pin_demo(path) for path in (source_path, receiver_path))
    controls = [(pin_demo(path), selections) for path, selections in control_sources]
    src_header, rec_header = (read_header(ref['path']) for ref in (source, receiver))
    io.require(legacy_build(src_header) and not legacy_build(rec_header)
               and recorded_map(src_header) == recorded_map(rec_header) == 'de_nuke',
               '14055/10231 Nuke source and converted Nuke receiver required')
    io.require(not (legacy_models or economy_knives) or (discover and rec_header[2] == 14200
               and len(legacy_models) <= 32 and len(economy_knives) <= 32
               and all(500 <= item < 600 for item in economy_knives)),
               'Authored weapon meshes require bounded discovery on protocol 14200')
    events = event_rows(source_path)
    io.require(events and events == event_rows(receiver_path), 'Receiver must preserve the original event sequence')
    tools = reviewed_tools()
    bulk_path = io.SCRATCH / BULK_INSPECTOR
    if discover and bulk_path.is_file():
        tools['bulk_create_inspector'] = io.pin(bulk_path)
        io.require(tools['bulk_create_inspector']['sha256'] == BULK_INSPECTOR_SHA256,
                   'Reviewed bulk creation inspector required')
    classes = {target[0] for target in (samples if discover else targets)}
    exclusions = []
    target_cells = creates(tools['inspector'], receiver, targets, discover=classes if discover else (),
                           exclusions=exclusions, bulk_tool=tools.get('bulk_create_inspector'))
    flat, vectors, assets = fields_for(receiver, tools, classes)
    schema_path = directory / 'schema.dem'
    candidate = directory / 'candidate.dem'
    directory.mkdir()
    ready = False
    try:
        before = read_states(receiver, tools['resident'], target_cells, assets, vectors, directory, 'before',
                             allow_unknown_assets=discover)
        calibration = {}
        if any(not vector for _, vector in before.values()):
            compatible = {rec_header[2]}
            if rec_header[2] == 14200:
                # The next installed protocol exposes the same typed bodygroup and asset fields.
                # Reconstruct values through the receiver serializer rather than copying wire bits.
                compatible.add(14201)
            io.require(controls and all(read_header(ref['path'])[2] in compatible for ref, _ in controls),
                       'Missing bodygroups require controls from a compatible protocol')
            for index, (control, selections) in enumerate(controls, 1):
                donor_cells = creates(tools['inspector'], control, {row[:3] for row in selections})
                donor_cells = {cell: cls for cell, cls in donor_cells.items()
                               if (cls, cell[3][0], cell[3][2], cell[2]) in selections and cell[1] == 7}
                io.require(len(donor_cells) == len(selections), 'One ordinary control create required per sample')
                donor_classes = set(donor_cells.values())
                _, donor_vectors, donor_assets = fields_for(control, tools, donor_classes)
                io.require(set(donor_vectors) == donor_classes, 'Each control must have a signed bodygroup vector')
                for key, vector in read_states(control, tools['resident'], donor_cells, donor_assets, donor_vectors,
                                               directory, f'control-{index:02d}').values():
                    io.require(vector and calibration.get(key, vector) == vector, f'Empty or conflicting control for {key}')
                    calibration[key] = vector
        knife_catalog = item_models(list(economy_knives)) if economy_knives else None
        knife_items = {row['item_def_index']: resource_id(row['model']) for row in knife_catalog['items']
                       if row['model'].startswith('weapons/models/knife/')} if knife_catalog else {}
        io.require(knife_items.keys() == set(economy_knives), 'Installed economy knife items required')
        model_paths = set(legacy_models)
        if knife_catalog:
            model_paths.update(row['model'] for row in knife_catalog['items'])
        model_evidence = installed_model_groups(model_paths, tools) if model_paths else {}
        legacy_ids = {resource_id(path) for path in legacy_models}
        legacy = {key: model_evidence[key] for key in legacy_ids}
        io.require(all(model['groups'] == ['body_@0_#&body_hd', 'body_@1_#&body_legacy', 'body_@2_#&body_hidden']
                       and model['masks'] == [1, 2] and model['default'] == 1 for model in legacy.values()),
                   'Unsupported installed legacy mesh group layout')
        if knife_catalog:
            io.require(knife_catalog['vpk'] == tools['model_archive']
                       and all(not model_evidence[key]['groups'] and model_evidence[key]['masks'] == [ALL_MESHES]
                               and model_evidence[key]['default'] == ALL_MESHES for key in knife_items.values()),
                       'Economy knife calibration requires a single ungrouped mesh')
        authored = authored_legacy_choices(before, calibration, legacy)
        knife_choices = economy_knife_choices(before, calibration, knife_items)
        calibration.update(authored | knife_choices)
        chosen, gaps = discover_repairs(before, calibration) if discover else (before, [])
        if calibration_receipt is not None:
            io.require(not gaps and not exclusions and len(chosen) == len(target_cells) > 0,
                       f'Incomplete weapon presentation inventory: {gaps}, excluded creates: {exclusions}')
        chosen_classes = {target_cells[cell] for cell in chosen}
        missing = chosen_classes - vectors.keys()
        edit_input, schema_info = receiver_path, None
        if missing:
            augmented, extension = extend(flat, set(missing), names=(BODYGROUPS,))
            resolved = bodygroup_paths(augmented, classes)
            io.require(all(tuple(resolved[cls]) == path for cls, path in vectors.items()), 'Existing vector path changed')
            vectors = {cls: tuple(path) for cls, path in resolved.items()}
        expected, frames, writes = plan_repairs(chosen, calibration, vectors)
        schedule = None
        if writes:
            if missing:
                with receiver_path.open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                    schema_info = extension | write_sendtable(data, augmented, schema_path)
                edit_input = schema_path
            schedule = dump(directory / 'schedule.json', dict(writes=writes))
            command = [tools['writer']['path'], '--create-only', edit_input, schedule['path'], candidate]
            result = subprocess.run(command, capture_output=True, timeout=420)
            log = directory / 'writer.log'
            log.write_bytes(result.stdout + result.stderr)
            io.require(result.returncode == 0 and result.stdout.startswith(f'applied {len(writes)} scheduled'.encode()),
                       f'Exact physical creation schedule failed. See {log}')
            check_envelope(edit_input, candidate, min(tick for _, tick in frames.values()), scheduled_frames=frames)
            output = pin_demo(candidate)
            verified = read_states(output, tools['resident'], target_cells, assets, vectors, directory, 'after',
                                   allow_unknown_assets=discover)
            io.require(verified == (before | expected),
                       'Asset identity, existing vectors or a restored creation copy differs')
            io.require(events == event_rows(candidate), 'Original game events changed')
            for name, flags in (('verify', []), ('roundtrip', ['--limit', '100000000', '--include-full-packets'])):
                result = subprocess.run([tools['schema']['path'], name, *flags, candidate], capture_output=True, timeout=420)
                (directory / f'{name}.log').write_bytes(result.stdout + result.stderr)
                result.check_returncode()
        else:
            output = receiver
        io.require(all(pin_demo(ref['path']) == ref for ref in (source, receiver, output, *(ref for ref, _ in controls)))
                   and all(io.pin(ref['path']) == ref for ref in (producer, *tools.values())), 'Input, tool or output changed')
        calibration_lineage = {}
        if calibration_receipt is not None:
            io.require(io.pin(calibration_receipt['path']) == calibration_receipt, 'Calibration receipt changed')
            calibration_lineage['calibration_receipt'] = calibration_receipt
        receipt = dump(directory / 'upgrade-receipt.json', dict(schema='weapon-bodygroups-upgrade.v1',
                       producer=producer, source=source, input=receiver, output=output,
                       control=controls[0][0] if len(controls) == 1 else None,
                       calibration_inputs=[dict(demo=ref, samples=selections) for ref, selections in controls],
                       authored_legacy_models=legacy, authored_legacy_choices=[
                           dict(asset=key, value=authored[key]) for key in sorted(authored)],
                       economy_knife_catalog=knife_catalog, economy_knife_choices=[
                           dict(asset=key, value=knife_choices[key], model=model_evidence[key[2]])
                           for key in sorted(knife_choices)],
                       tools=tools, targets=targets, samples=samples, discovery=discover, unmatched=gaps,
                       excluded_creates=exclusions,
                       schema_extension=schema_info, schedule=schedule,
                       changed_frames=frames, physical_creates_checked=len(target_cells), events_preserved=len(events),
                       choices=[dict(packet=cell[:3], actor=cell[3], asset=key, previous=before[cell][1], value=value)
                                for cell, (key, value) in expected.items()],
                       native_pose_qualified=False, conversion_qualified=False, promoted=False,
                       **calibration_lineage))
        ready = True
        return receipt, output
    finally:
        if schema_path.is_file():
            retire(schema_path, directory)
        if not ready and candidate.is_file():
            retire(candidate, directory)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path, help='Original Nuke demo')
    for name in ('receiver', 'out'):
        parser.add_argument(f'--{name}', required=True, type=Path)
    parser.add_argument('--control', type=Path, help='Compatible recorded demo when a target vector is missing')
    target_mode = parser.add_mutually_exclusive_group(required=True)
    target_mode.add_argument('--target', action='append', default=[], type=lambda raw: selection(raw, sample=False))
    target_mode.add_argument('--discover', action='store_true', help='Scan all receiver creates in calibrated classes')
    parser.add_argument('--sample', action='append', default=[], type=lambda raw: selection(raw, sample=True))
    parser.add_argument('--sample-from', action='append', nargs=2, default=[], metavar=('DEMO', 'CREATE'),
                        help='Add CLASS:ENTITY:SERIAL:CREATE_TICK from an additional recorded demo')
    parser.add_argument('--calibration-receipt', type=Path,
                        help='Reuse checked calibration and refuse gaps in the discovered weapon classes')
    parser.add_argument('--authored-legacy-model', action='append', default=[], metavar='MODEL',
                        help='Check installed model groups for a legacy mesh with a matching HD control')
    parser.add_argument('--economy-knife-item', action='append', default=[], type=int, metavar='ITEM',
                        help='Calibrate an installed economy knife mesh from its recorded default carrier')
    args = parser.parse_args(argv)
    try:
        io.require(bool(args.control) == bool(args.sample), '--control and --sample must be used together')
        controls = defaultdict(list)
        calibration = {}
        if args.calibration_receipt is not None:
            io.require(args.discover, '--calibration-receipt requires --discover')
            ref, prior = document(args.calibration_receipt)
            io.require(prior['schema'] == 'weapon-bodygroups-upgrade.v1' and prior['discovery'] is True
                       and not prior['unmatched'] and not prior['excluded_creates']
                       and prior['physical_creates_checked'] > 0 and prior['calibration_inputs'],
                       'Complete weapon bodygroup calibration receipt required')
            for entry in prior['calibration_inputs']:
                recorded = entry['demo']
                path = Path(recorded['path'])
                io.require(pin_demo(path) == recorded, 'A recorded calibration demo changed')
                controls[path].extend(tuple(sample) for sample in entry['samples'])
            args.authored_legacy_model = sorted(set(args.authored_legacy_model) |
                                                {row['path'] for row in prior['authored_legacy_models'].values()})
            args.economy_knife_item = sorted(set(args.economy_knife_item) |
                                           {row['item_def_index'] for row in
                                            (prior['economy_knife_catalog'] or {}).get('items', [])})
            calibration['calibration_receipt'] = ref
        if args.control:
            controls[args.control.resolve()].extend(args.sample)
        for path, sample in args.sample_from:
            controls[Path(path).resolve()].append(selection(sample, sample=True))
        receipt, output = build(args.demo, args.receiver, list(controls.items()), args.target, args.out,
                                discover=args.discover, legacy_models=args.authored_legacy_model,
                                economy_knives=args.economy_knife_item, **calibration)
    except (ValueError, KeyError, OSError, argparse.ArgumentTypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'Weapon bodygroup stage failed: {error}\n')
    print(json.dumps(dict(receipt=receipt, output=output)))
    return 0
