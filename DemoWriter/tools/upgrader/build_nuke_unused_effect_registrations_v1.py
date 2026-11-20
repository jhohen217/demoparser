"""Omit two obsolete r22 registrations after checking packet and map use."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import struct
import subprocess

import cramjam

from replace_resource_manifest_paths import digest, manifest_inventory, repair
from resource_manifest_codec import decode_manifest
from restore_probe import fields, frames, messages
from source2_resource_id import resource_id

from .audit_nuke_precache_dependencies_v1 import ARCHIVES, directory, io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows


CASING = 'particles/weapons/cs_weapon_fx/weapon_shell_casing_50cal.vpcf'
SCRIPT = 'source_ts/2v2_enable.vts'
LUMP = 'maps/de_nuke/entities/default_ents.vents_c'


def particle_creates(data):
    """Count the recorded fixed64 names of direct particle creates."""
    counts = Counter()
    for _, command, _, raw, _ in frames(data):
        kind = command & ~64
        if kind not in (7, 8, 13):
            continue
        packet = bytes(cramjam.snappy.decompress_raw(raw)) if command & 64 else raw
        if kind == 13:
            packet = next((v for n, w, v, _ in fields(packet) if n == 2 and w == 2), b'')
        stream = next((v for n, w, v, _ in fields(packet) if n == 3 and w == 2), b'')
        for typ, body, *_ in messages(stream):
            if typ == 145:
                create, = (v for n, w, v, _ in fields(body) if n == 4 and w == 2)
                name, = (struct.unpack('<Q', v)[0] for n, w, v, _ in fields(create) if n == 1 and w == 1)
                counts[name] += 1
    return counts


def script_manifest(data, record):
    """Verify the script is registered by the map-load spawn group."""
    for frame_index, (_, command, tick, raw, _) in enumerate(frames(data)):
        if frame_index != record['frame_index']:
            continue
        io.require(command & ~64 == 15 and tick == record['tick'], 'Spawn group frame changed')
        body = bytes(cramjam.snappy.decompress_raw(raw)) if command & 64 else raw
        for num, wire, stream, _ in fields(body):
            if (num, wire) != (3, 2):
                continue
            for index, (typ, msg, *_) in enumerate(messages(stream)):
                if typ != 8 or index != record['message_index']:
                    continue
                values = {n: (w, v) for n, w, v, _ in fields(msg)}
                blob = values[8][1]
                if digest(blob) != record['manifest_sha256']:
                    continue
                io.require(SCRIPT in decode_manifest(blob).paths()
                           and values[1] == (2, b'de_nuke')
                           and values[3] == (2, b'mapload')
                           and values[20] == (2, b'default'),
                           'One default Nuke map-load registration required')
                return dict(world='de_nuke', filter='mapload', group='default')
    raise ValueError('Pinned Nuke spawn group was not found')


def map_lump(cli, path):
    ref, _ = directory(path)
    out = subprocess.run([str(cli), '-i', str(path), '-f', LUMP, '-b', 'DATA'],
                         capture_output=True, check=True, timeout=60)
    io.require(not out.stderr and 0 < len(out.stdout) < 16*1024**2, 'Bounded entity lump dump required')
    text = out.stdout.decode('utf8')
    io.require(LUMP in text and '--- Data for block "DATA" ---' in text and directory(path)[0] == ref,
               'Exact map entity data required')
    wingman_intro = all(s in text for s in ('counterterrorist_wingman_intro', 'terrorist_wingman_intro'))
    return dict(vpk=ref, lump=LUMP, dump_sha256=hashlib.sha256(out.stdout).hexdigest().upper(),
                has_script_path=SCRIPT in text, has_enable_wingman='"EnableWingman"' in text,
                has_wingman_intro=wingman_intro)


def main():
    from audit_manifest_runtime_bindings import scan_demo

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('model-probe', 'asset-identities', 'historical-map', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    prior_ref, prior = io.document(args.model_probe)
    identity_ref, identities = io.document(args.asset_identities)
    parent = prior['candidate']
    io.require(prior['schema'] == 'r22-obsolete-model-precache-probe.v1'
               and identities['candidate'] == parent and pin_demo(parent['path']) == parent,
               'Exact r22 candidate and archived asset identities required')
    data = read_demo(parent['path'])
    inventory = manifest_inventory(data)
    casing, = (row for row in inventory if CASING in row['paths'])
    script, = (row for row in inventory if SCRIPT in row['paths'])
    io.require((casing['command'], casing['network_type'], casing['tick']) == (8, 40, 0xffffffff)
               and (script['command'], script['network_type']) == (15, 8), 'Expected two registration containers')
    spawn = script_manifest(data, script)
    archive_refs = {}
    names = defaultdict(set)
    for key, path in ARCHIVES.items():
        archive_refs[key], (_, _, entries) = directory(io.GAME/path)
        io.require(CASING+'_c' not in entries and SCRIPT+'_c' not in entries, 'Registered resource is now available')
        for filename in entries:
            if filename.endswith('.vpcf_c'):
                name = filename.removesuffix('_c')
                names[resource_id(name)].add(name)
    counts = particle_creates(data)
    io.require(counts and all(len(names[key]) == 1 for key in counts)
               and resource_id(CASING) not in counts, 'Every recorded particle must resolve without the legacy casing')
    lookup = {resource_id(p): [p] for p in (CASING, SCRIPT)}
    audit = scan_demo(data, lookup, [CASING, SCRIPT])
    coverage = audit['typed_join_coverage']
    io.require(coverage['particle_manager_user_messages'] == 0
               and coverage['particle_name_index_values'] == sum(counts.values())
               and not audit['exact_candidate_path_literal_hits'],
               'Unclassified particle messages or literal resource references remain')

    cli = Path(identities['vrf']['path'])
    io.require(io.pin(cli) == identities['vrf'], 'Pinned resource reader required')
    old = map_lump(cli, args.historical_map)
    current = map_lump(cli, io.GAME/ARCHIVES['map'])
    io.require(old['has_script_path'] and old['has_enable_wingman'] and not current['has_script_path']
               and not current['has_enable_wingman'] and current['has_wingman_intro'],
               'Current map must retain separate Wingman setup without the old script')
    interim, casing_edit = repair(data, {}, parent['sha256'], casing['manifest_sha256'], remove=[CASING])
    result, script_edit = repair(interim, {}, digest(interim), script['manifest_sha256'], remove=[SCRIPT])
    io.require(casing_edit['changed_frames'] == [casing['frame_index']]
               and script_edit['changed_frames'] == [script['frame_index']], 'Only the two selected frames may change')
    for first, second in zip(inventory, manifest_inventory(result), strict=True):
        io.require(second['paths'] == [p for p in first['paths'] if p not in {CASING, SCRIPT}]
                   and all(first[k] == second[k] for k in ('frame_index', 'command', 'tick', 'network_type', 'message_index')),
                   'Other resource registrations changed')
    args.out.mkdir()
    output = args.out/'candidate.dem'
    with output.open('xb') as file:
        file.write(result)
    events = event_rows(Path(parent['path']))
    io.require(event_rows(output) == events, 'Game events changed')
    tools = Toolset()
    writer = str(tools.tool('demo-writer'))
    checks = []
    for command in ([writer, 'verify', str(output)],
                    [writer, 'roundtrip', str(output), '--limit', '100000000', '--include-full-packets']):
        run = subprocess.run(command, capture_output=True, text=True, check=True, timeout=180)
        checks.append(dict(command=command, exit_code=run.returncode, stdout=run.stdout[-3000:]))
    tools.check_unchanged()
    io.require(pin_demo(parent['path']) == parent and io.pin(args.model_probe) == prior_ref
               and io.pin(args.asset_identities) == identity_ref and io.pin(cli) == identities['vrf']
               and all(directory(io.GAME/path)[0] == archive_refs[k] for k, path in ARCHIVES.items()),
               'Inputs changed during preparation')
    report = dict(schema='r22-unused-effect-registration-probe.v1', producer=io.pin(__file__),
                  parent=parent, previous_model_probe=prior_ref, asset_identities=identity_ref,
                  installed_indices=archive_refs, old_lump=old, installed_lump=current, map_spawn_group=spawn,
                  particle_counts={next(iter(names[key])): count for key, count in sorted(counts.items())},
                  recorded_particle_creates=sum(counts.values()), runtime_binding_coverage=coverage,
                  edits=[casing_edit, script_edit], events_preserved=len(events), writer_checks=checks,
                  candidate=pin_demo(output), dynamic_effects_qualified=False, native_pending=True,
                  conversion_qualified=False, promoted=False)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), candidate=report['candidate'], particle_creates=sum(counts.values()))))


if __name__ == '__main__':
    main()
