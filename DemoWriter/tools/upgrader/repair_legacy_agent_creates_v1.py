"""Register shipped AG2 counterparts and update typed legacy pawn model fields."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from replace_resource_manifest_paths import digest, repair as register
from tools.source2_resource_id import resource_id

from .apply_bounded_timing_timeline_v1 import retire
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .weapon_model_resources_v1 import manifest_paths_before_playback, read_vpk_entry, vpk_entries


def destination(path):
    return 'agents/' + path.removeprefix('characters/')


def location(row):
    return (row['tick'], row['entity_id'], row['class_id'], row['serial'], tuple(row['field_path']))


def capture_matches(tools, demo, names, scratch):
    query = scratch / 'resource-ids.json'
    result = scratch / 'typed-matches.json'
    query.write_text(json.dumps(dict(candidate_path_resource_ids={
        name: f'0x{resource_id(name):016X}' for name in names})), encoding='utf8')
    reader = tools.tool('audit-typed-resource-handles')
    try:
        subprocess.run([str(reader), str(demo), str(query), str(result)], check=True,
                       capture_output=True, timeout=300)
        report = json.loads(result.read_text(encoding='utf8'))
        io.require(report['source_demo_sha256'] == pin_demo(demo)['sha256'] and
                   report['candidate_ids_sha256'] == io.pin(query)['sha256'] and
                   report['exporter_sha256'] == io.pin(reader)['sha256'], 'Typed audit input changed')
        return report['matches']
    finally:
        for path in (query, result):
            if path.exists():
                retire(path, scratch)


def schedule_model_writes(rows, mapping):
    creates = {}
    physical_writes = {}
    for row in rows:
        names = row['warning_paths']
        io.require(row['class_name'] == 'CCSPlayerPawn' and row['field_name'].endswith('.m_hModel') and
                   row['schema_type'] == 'CStrongHandle< InfoForResourceTypeCModel >' and len(names) == 1,
                   'Legacy agent reference is outside the supported pawn model field')
        address = location(row)
        name = names[0]
        io.require(row['value'] == f'U64({resource_id(name)})', 'Legacy resource ID differs')
        role = row['record_kind']
        if role == 'effective_create_snapshot':
            io.require(creates.setdefault(address, mapping[name]) == mapping[name], 'Ambiguous agent create')
        else:
            io.require(role == 'packet_write', 'Unknown typed model observation')
            io.require(physical_writes.setdefault(address, mapping[name]) == mapping[name],
                       'Ambiguous agent model packet write')
    io.require(all(address not in creates or creates[address] == target for address, target in physical_writes.items()),
               'Same-label agent model create and packet write disagree')
    return creates, {address: target for address, target in physical_writes.items() if address not in creates}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('demo', type=Path)
    p.add_argument('--scheduler', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args(argv)
    fresh_directory(a.out)
    source, scheduler = pin_demo(a.demo), io.pin(a.scheduler)
    io.require(a.scheduler.name == 'schedule-entity-fields-indexed.exe', 'Indexed create writer required')
    tools = Toolset()
    data = a.demo.read_bytes()
    vpk = io.GAME / 'csgo/pak01_dir.vpk'
    vpk_ref = io.pin(vpk)
    entries, start = vpk_entries(vpk.read_bytes())
    registered = manifest_paths_before_playback(data)
    mapping = {path: destination(path) for path in sorted(registered)
               if path.endswith('.vmdl') and path.startswith(('characters/models/ctm_', 'characters/models/tm_'))
               and destination(path) + '_c' in entries}
    io.require(mapping, 'No installed legacy-agent counterparts found in the registered resources')
    a.out.mkdir()
    candidate = a.out / 'candidate.dem'
    with TemporaryDirectory(dir=a.out, prefix='temporary-') as directory:
        scratch = Path(directory)
        rows = capture_matches(tools, a.demo, mapping, scratch)
        creates, deltas = schedule_model_writes(rows, mapping)
        io.require(creates or deltas, 'No legacy agent model writes found')
        names_by_id = {resource_id(name): name for name in mapping}
        used = {names_by_id[int(row['resource_id'], 16)] for row in rows}
        files = {mapping[old]: read_vpk_entry(vpk, start, entries[mapping[old] + '_c'])[1] for old in sorted(used)}
        edits = defaultdict(dict)
        for old in sorted(used):
            if mapping[old] not in registered:
                edits[registered[old]['manifest_sha256']][old] = mapping[old]
        registrations = []
        for manifest_sha, replacements in sorted(edits.items()):
            data, receipt = register(data, replacements, digest(data), manifest_sha, retain_originals=True)
            registrations.extend(receipt['manifest_receipts'])
        io.require(set(manifest_paths_before_playback(data)) == set(registered) | files.keys(),
                   'Agent registrations changed other resources')
        stage = scratch / 'registration.dem'
        seeded = scratch / 'with-model-creates.dem'
        plan = scratch / 'model-schedule.json'
        try:
            stage.write_bytes(data)
            del data
            passes = [('--create-only', creates, stage, seeded if deltas else candidate),
                      ('--replace-existing-delta-writes', deltas, seeded if creates else stage, candidate)]
            with (a.out / 'scheduler.log').open('x', encoding='utf8') as log:
                for mode, fields, origin, output in passes:
                    if not fields:
                        continue
                    writes = [dict(tick=t, entity_index=pawn, class_id=cls, serial=serial, field_path=path,
                                   value=dict(type='u64', value=resource_id(name)))
                              for (t, pawn, cls, serial, path), name in sorted(fields.items())]
                    plan.write_text(json.dumps(dict(writes=writes)), encoding='utf8')
                    subprocess.run([str(a.scheduler), mode, str(origin), str(plan), str(output)],
                                   check=True, stdout=log, stderr=subprocess.STDOUT, timeout=300)
            after = capture_matches(tools, candidate, sorted(mapping.keys() | files.keys()), scratch)
            io.require(all(name not in mapping for row in after for name in row['warning_paths']),
                       'Legacy agent handles remain')
            exact = {location(row): row['warning_paths'][0] for row in after
                     if row['record_kind'] == 'effective_create_snapshot' and location(row) in creates}
            io.require(exact == creates, 'Repaired model creates differ from the plan')
            exact_deltas = {location(row): row['warning_paths'][0] for row in after
                            if row['record_kind'] == 'packet_write' and location(row) in deltas}
            io.require(exact_deltas == deltas, 'Repaired model deltas differ from the plan')
        finally:
            for path in (stage, seeded, plan):
                if path.exists():
                    retire(path, scratch)
    events = event_rows(a.demo)
    io.require(events == event_rows(candidate), 'Source events changed')
    for pattern in (['verify'], ['roundtrip', '--limit', '100000000', '--include-full-packets']):
        run = subprocess.run([str(tools.tool('demo-writer')), *pattern, str(candidate)],
                             check=True, capture_output=True, timeout=300)
        (a.out / (pattern[0] + '.log')).write_bytes(run.stdout + run.stderr)
    tools.check_unchanged()
    io.require(pin_demo(a.demo) == source and io.pin(a.scheduler) == scheduler and io.pin(vpk) == vpk_ref,
               'Agent repair inputs changed')
    result = dict(schema='legacy-agent-create-repair.v1', source=source, output=pin_demo(candidate),
                  scheduler=scheduler, installed_vpk=vpk_ref, current_model_payloads=files,
                  registrations=registrations, model_creates=len(exact), model_deltas=len(exact_deltas),
                  pawns=len({k[1] for k in creates.keys() | deltas.keys()}),
                  source_events=len(events), native_animation_qualified=False, frames_saved=0, promoted=False)
    (a.out / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
