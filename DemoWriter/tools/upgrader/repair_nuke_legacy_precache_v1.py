"""Normalize the known legacy registrations in a 14055/10231 conversion."""

from collections import Counter, defaultdict
import json
import re
import struct
import subprocess

from bitarray import bitarray
from replace_resource_manifest_paths import digest, manifest_inventory, repair
from source2_resource_id import resource_id
from tools.inventory_animated_assets import class_names

from . import numeric_evidence_destination_2000947_v1 as large
from .audit_network_baseline_updates_v1 import replay
from .audit_nuke_precache_dependencies_v1 import ARCHIVES, compiled, dependency_census, directory, io
from .build_nuke_unused_effect_registrations_v1 import CASING, SCRIPT, script_manifest
from .demo_file_io_v1 import pin_demo, read_demo
from .external_cs2_upgrader_v1 import payload, wire
from .repair_nuke_class_model_baselines_v1 import inspect_baseline, rewrite, rewrite_update, startup
from .weapon_model_resources_v1 import read_vpk_entry, registered_before_playback


# See Nuke window geometry reference and the 2000947 effect registration report.
MAP_SHA = 'AB56860B13C86EAD3F0F17F1488E4CEC44AC0208DBFDDA9F1FECB5D5E769D4A7'
WINDOW_IDS = {19794: 21604, 19795: 21605, 19806: 21616, 19807: 21617,
              19818: 21628, 19819: 21629, 19830: 21640, 19831: 21641}


def window(number):
    return f'maps/de_nuke/entities/{number}_window_additive_{number}_2.vmdl'


WINDOWS = {window(old): window(new) for old, new in WINDOW_IDS.items()}
OBSOLETE_MODELS = {
    f'models/weapons/{name}.vmdl' for name in (
        'v_axe', 'v_breachcharge', 'v_bumpmine', 'v_fists', 'v_hammer', 'v_repulsor',
        'v_shield', 'v_sonar_bomb', 'v_spanner', 'v_tablet', 'w_eq_fists', 'w_eq_shield',
        *(f'shield_gibs/shield_gib{i}' for i in range(1, 11)),
    )
}


def missing(path, archives):
    return not any(compiled(path) in entries for _, _, entries in archives.values())


def plan(records, archives, *, nuke=True):
    locations = defaultdict(list)
    for row in records:
        for path in row['paths']:
            locations[path].append(row)
    signon_mapping = {}
    for path in locations:
        if path.startswith('phase2/weapons/') and path.endswith('_ag2.vmdl'):
            current = path.removeprefix('phase2/').removesuffix('_ag2.vmdl') + '.vmdl'
            if compiled(current) in archives['game'][2]:
                signon_mapping[path] = current
    selected = []
    for context, mapping, removal in (
        ((8, 40), signon_mapping, OBSOLETE_MODELS | {CASING}),
        ((15, 8), WINDOWS if nuke else {}, {SCRIPT} if nuke else set()),
    ):
        absent = {path for path in (mapping.keys() | removal) & locations.keys()
                  if missing(path, archives)}
        if not absent:
            continue
        row = locations[min(absent)][0]
        io.require(all(locations[path] == [row] for path in absent)
                   and (row['command'], row['network_type']) == context
                   and (context != (8, 40) or row['tick'] == 0xffffffff),
                   'Legacy paths must occur once in the expected sign-on or map-load manifest')
        selected.append((row, {p: mapping[p] for p in sorted(absent & mapping.keys())}, absent & removal))
    return selected


def baseline_uses(data, paths):
    def bits(raw):
        result = bitarray(endian='little')
        result.frombytes(raw)
        return result

    encodings = {path: bits(wire.encvar(resource_id(path))) for path in paths}
    checked = {}
    uses = defaultdict(set)
    update_sites = {}

    def visit(_, origin, key, value):
        if value not in checked:
            raw = bits(value)
            checked[value] = tuple(path for path, pattern in encodings.items() if raw.find(pattern) != -1)
        for path in checked[value]:
            uses[(key, value, path)].add(origin)

    def update(frame, index, body, fmt, position, key, entry):
        if checked[entry.value]:
            _, _, rows = update_sites.setdefault((frame, index), (body, fmt, []))
            rows.append((position, key, entry))

    replay(data, observe_value=visit, observe_update=update)
    return dict(uses), len(checked), update_sites


def repair_alias_baselines(data, uses, update_sites, mapping, output):
    prefix, _ = startup(data)
    classes = class_names(prefix)
    schema = output/'schema-prefix.dem'
    schema.write_bytes(prefix)
    tools = [io.pin(io.ROOT/'DemoWriter/target/release'/name)
             for name in ('restore-baseline.exe', 'restore-models.exe')]
    inspector, writer = (ref['path'] for ref in tools)
    before = output/'baseline-in.bin'
    edits, details = {}, []
    for (key, value, path), origins in uses.items():
        io.require(path in mapping and key is not None and (key, value) not in edits,
                   'Unsupported stored baseline resource: '+path)
        class_id = int(key.split(b':')[0])
        old, new = resource_id(path), resource_id(mapping[path])
        before.write_bytes(value)
        fields = inspect_baseline(inspector, schema, before, class_id)
        model, = [row for row in fields if row['name'].split('.')[-1] == 'm_hModel'
                  and row['value'] == f'U64({old})']
        field_path = ','.join(map(str, model['path']))
        after = output/f'baseline-{len(details):03d}.bin'
        check = subprocess.run([writer, 'baseline', str(schema), str(before), str(after),
                                str(class_id), field_path, str(old), str(new)],
                               capture_output=True, check=True, text=True, timeout=90)
        io.require('baseline model ' in check.stdout, 'Typed baseline writer receipt missing')
        encoded = wire.encvar(new)
        expected = [dict(r, value=f'U64({new})', bits=encoded.hex(), bit_length=len(encoded)*8)
                    if r == model else r for r in fields]
        io.require(inspect_baseline(inspector, schema, after, class_id) == expected,
                   'Non-model baseline field changed during alias repair')
        edits[key, value] = after.read_bytes()
        details.append(dict(key=key.decode('ascii'), class_name=classes[class_id], old=path,
                            new=mapping[path], origins=sorted(origins), field_path=model['path']))
    updates = defaultdict(dict)
    for (frame, index), (prior, fmt, entries) in update_sites.items():
        replacements = {position: (entry, edits[key, entry.value]) for position, key, entry in entries}
        after = rewrite_update(prior, fmt, replacements)
        updates[frame][index] = (prior, after, [key for _, key, _ in entries])
    path = output/'alias-baselines.dem'
    changes, copies = rewrite(data, path, lambda key, value: edits.get((key, value), value), updates)
    io.require(all(io.pin(ref['path']) == ref for ref in tools), 'Baseline tools changed')
    return path, dict(tools=tools, replacements=details, frames=len(changes),
                      copies=sum(copies.values()), update_messages=sum(map(len, updates.values())),
                      update_copies=sum(n for (kind, _), n in copies.items() if kind == 'update'),
                      intermediate=pin_demo(path))


def packet_use(data, targets, particle_ids=None):
    # Search decoded packet/frame literals separately from the compressed manifests.
    names = re.compile(b'|'.join(re.escape(p.encode('utf8')) for p in sorted(targets)))
    counts = Counter()
    for frame in wire.frames(data):
        kind = frame[1] & ~64
        raw = payload(frame)
        io.require(not names.search(raw), f'Legacy path literal in frame at offset {frame[0]}')
        if particle_ids is None or kind not in (7, 8, 13):
            continue
        if kind == 13:
            raw = next((v for n, w, v, _ in wire.fields(raw) if (n, w) == (2, 2)), b'')
        for n, w, stream, _ in wire.fields(raw):
            if (n, w) != (3, 2):
                continue
            for message, body, *_ in wire.messages(stream):
                if message == 72:
                    wrapped = [v for n, w, v, _ in wire.fields(body) if (n, w) == (1, 0)]
                    io.require(145 not in wrapped, 'Wrapped particle messages need an identity audit')
                if message != 145:
                    continue
                fields = list(wire.fields(body))
                ops = [v for n, w, v, _ in fields if (n, w) == (1, 0)]
                op = ops[0] if ops else 0
                shape = [(n, w) for n, w, _, _ in fields if n > 2]
                io.require(len(ops) <= 1 and (op, shape) in ((0, [(4, 2)]), (5, [(12, 2)])),
                           'Unclassified recorded particle operation')
                counts[op] += 1
                if op == 0:
                    create, = (v for n, w, v, _ in fields if (n, w) == (4, 2))
                    name, = (struct.unpack('<Q', v)[0] for n, w, v, _ in wire.fields(create)
                             if (n, w) == (1, 1))
                    io.require(name != resource_id(CASING) and len(particle_ids.get(name, ())) == 1,
                               'Particle create must resolve uniquely without the retired casing')
    io.require(particle_ids is None or counts[0], 'Recorded particle create evidence required')
    return dict(counts)


def typed_uses(parent, paths, toolset, output):
    ids = output/'model-ids.json'
    ids.write_text(json.dumps(dict(candidate_path_resource_ids={
        p: f'0x{resource_id(p):016X}' for p in sorted(paths)}), indent=2)+'\n', encoding='utf8')
    ids_ref = io.pin(ids)
    audit = output/'typed-model-use.json'
    exporter = toolset.tool('audit-typed-resource-handles')
    subprocess.run([str(exporter), parent['path'], str(ids), str(audit)],
                   check=True, capture_output=True, timeout=600)
    typed_ref, typed = io.document(audit)
    io.require(io.pin(ids) == ids_ref and typed['candidate_ids_sha256'] == ids_ref['sha256']
               and typed['source_demo_sha256'] == parent['sha256']
               and typed['exporter_sha256'] == toolset.receipt()['tools']['audit-typed-resource-handles']['sha256']
               and typed['candidate_resource_paths'] == len(paths) and not typed['matches'],
               'Legacy model still has a typed reference or the audit cannot bind its inputs')
    return typed_ref


def repair_precache(source, candidate, output, toolset, *, map_name='de_nuke'):
    parent = pin_demo(source)
    data = read_demo(source)
    io.require(digest(data) == parent['sha256'], 'Precache parent changed')
    records = manifest_inventory(data)
    refs, archives = {}, {}
    archive_paths = dict(ARCHIVES, map=f'csgo/maps/{map_name}.vpk')
    for namespace, name in archive_paths.items():
        refs[namespace], archives[namespace] = directory(io.GAME/name)
    steps = plan(records, archives, nuke=map_name == 'de_nuke')
    replacements = {old: new for _, mapping, _ in steps for old, new in mapping.items()}
    removals = {path for _, _, removed in steps for path in removed}
    registered_models = {replacements.get(path, path) for row in records for path in row['paths']
                         if path.startswith('maps/') and path.endswith(('.vmdl', '.vmdl_c')) and path not in removals}
    map_models = dict(map=map_name, archive=refs['map'], registered=len(registered_models),
                      unresolved=sorted(path for path in registered_models if missing(path, archives)))
    registration_targets = replacements.keys() | removals
    # Brush repair can replace a registration while leaving the class default
    # on its historical model. Scan known geometry aliases independently.
    windows = {old: new for old, new in WINDOWS.items()
               if map_name == 'de_nuke' and missing(old, archives) and compiled(new) in archives['map'][2]}
    models = windows.keys() | {p for p in registration_targets if p.endswith('.vmdl')}
    hits, baseline_values, updates = baseline_uses(data, models) if models else ({}, 0, {})
    if not steps and not hits:
        candidate.hardlink_to(source)
        return dict(status='NO_KNOWN_LEGACY_PRECACHE_OR_BASELINE_REFERENCES', rewrites=[],
                    registered_map_models=map_models, distinct_baseline_values_checked=baseline_values, output=pin_demo(candidate))
    output.mkdir()

    stored_aliases = {path: windows[path] for _, _, path in hits if path in windows}
    baseline_mapping = replacements | stored_aliases
    targets = registration_targets | stored_aliases.keys()
    current_paths = {}
    for namespace, paths in (
        ('game', {new for old, new in replacements.items() if old not in WINDOWS}),
        ('map', {new for old, new in baseline_mapping.items() if old in WINDOWS}),
    ):
        archive, start, entries = archives[namespace]
        for path in sorted(paths):
            _, current_paths[path] = read_vpk_entry(archive, start, entries[compiled(path)])
    if SCRIPT in removals or any(path in WINDOWS for path in baseline_mapping):
        map_ref = large.pin(io.GAME/archive_paths['map'])
        io.require(map_ref['sha256'] == MAP_SHA, 'Window and Wingman proof requires the compared Nuke archive')
    else:
        map_ref = None
    if SCRIPT in removals:
        script_manifest(data, next(row for row, _, removed in steps if SCRIPT in removed))

    checked_targets = {compiled(p) for p in targets}
    roots = ({compiled(p) for row in records for p in row['paths']} |
             {compiled(p) for p in baseline_mapping.values()} | archives['map'][2].keys())
    dependencies = dependency_census(roots, archives, checked_targets)
    io.require(not any(dependencies['warned_reference_parents'].values()),
               'Legacy resource still has an installed static dependency')
    particle_ids = None
    if CASING in removals:
        particle_ids = defaultdict(set)
        for _, _, entries in archives.values():
            for path in entries:
                if path.endswith('.vpcf_c'):
                    name = path.removesuffix('_c')
                    particle_ids[resource_id(name)].add(name)
    particle_counts = packet_use(data, targets, particle_ids)
    registered_models = {p for p in registration_targets if p.endswith('.vmdl')}
    typed = typed_uses(parent, registered_models, toolset, output) if registered_models else None
    baseline_repair = None
    stage_input = parent
    if hits:
        alias_stage, baseline_repair = repair_alias_baselines(data, hits, updates, baseline_mapping, output)
        stage_input = baseline_repair['intermediate']
        del data
        data = read_demo(alias_stage)
        io.require(not baseline_uses(data, models)[0], 'Legacy model identity still present in repaired baselines')

    signon_counterparts = {compiled(path) for row, mapping, _ in steps if row['command'] == 8
                           for path in mapping.values()}
    rewrites = []
    for row, mapping, removed in steps:
        expected_hash = rewrites[-1]['output_sha256'] if rewrites else stage_input['sha256']
        data, change = repair(data, mapping, expected_hash, row['manifest_sha256'], remove=removed)
        io.require(change['changed_frames'] == [row['frame_index']] and len(change['manifest_receipts']) == 1,
                   'Only the selected resource manifest may change')
        rewrites.append(change)
    for old, new in zip(records, manifest_inventory(data), strict=True):
        expected = [replacements.get(path, path) for path in old['paths'] if path not in removals]
        io.require(new['paths'] == expected and all(old[k] == new[k] for k in (
            'frame_index', 'command', 'tick', 'network_type', 'message_index')),
            'Manifest edits changed an unrelated path or message')
    if signon_counterparts:
        registered_before_playback(data, signon_counterparts)
    io.require(pin_demo(source) == parent
               and all(directory(io.GAME/name)[0] == refs[key] for key, name in archive_paths.items())
               and (map_ref is None or large.pin(map_ref['path']) == map_ref),
               'Precache stage inputs changed')
    toolset.check_unchanged()
    with candidate.open('xb') as stream:
        io.require(stream.write(data) == len(data), 'Incomplete precache candidate write')
    result = pin_demo(candidate)
    expected_output = rewrites[-1]['output_sha256'] if rewrites else stage_input['sha256']
    io.require(result['sha256'] == expected_output, 'Candidate differs from verified repair')
    return dict(status='LEGACY_PRECACHE_CHECKED', producer=io.pin(__file__),
                parent=parent, output=result, rewrites=rewrites,
                replaced_paths=replacements, removed_paths=sorted(removals), installed_indices=refs,
                map=map_ref, registered_map_models=map_models, installed_replacement_payloads=current_paths,
                checked_dependency_payloads=dependencies['crc_and_rerl_checked'],
                unresolved_dependency_payloads=dependencies['unresolved_payloads'],
                typed_model_audit=typed, distinct_baseline_values_checked=baseline_values,
                repaired_alias_baselines=baseline_repair, particle_operations=particle_counts)
