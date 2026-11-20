"""Build a bounded null-ambient-cube control for an exact r22 camera view."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from .apply_bounded_timing_timeline_v1 import check_envelope
from .build_legacy_timing_timeline_pilot_v1 import Lifetimes
from .build_r22_braking_probes_v1 import SOURCE_SHA256, WRITER_SHA256
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows


AMBIENT = 'm_Entity_hLightProbeTexture_AmbientCube'
PROBE_CLASS = 'CEnvLightProbeVolume'
EXPECTED_PROBES = {(812, 59, 502), (852, 59, 176)}
CLEAR = 633
SAMPLE = 636
RESTORE = 638
SCHEMA_READER_SHA256 = '491EA220D004EE3143D7B46677A659D3FD798C462E8BE87D60A70205076E2C30'


def ambient_path(reader, demo, class_name):
    raw = subprocess.check_output([reader, 'class-paths', demo, '--class', class_name],
                                  timeout=90, text=True, encoding='utf8')
    rows = [line.split('\t', 1) for line in raw.splitlines()]
    paths = [json.loads(path) for name, path in rows if name == AMBIENT]
    io.require(len(paths) == 1, 'One exact ambient texture path required for ' + class_name)
    return paths[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source, writer = pin_demo(args.demo), io.pin(args.writer)
    io.require(source['sha256'] == SOURCE_SHA256 and writer['sha256'] == WRITER_SHA256,
               'Exact r22 control parent and reviewed writer required')
    tools = Toolset()
    reader = tools.tool('demo-writer')
    schema_reader = io.pin(Path(writer['path']).with_name('demo-writer.exe'))
    io.require(schema_reader['sha256'] == SCHEMA_READER_SHA256, 'Reviewed schema reader required')
    field_path = ambient_path(schema_reader['path'], source['path'], PROBE_CLASS)
    events = json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')), source['path']],
                                               timeout=120))
    lifetime = Lifetimes(events)
    probes = set()
    for row in events:
        if row['class_name'] != PROBE_CLASS or row['kind'] != 'create' or row['checkpoint']:
            continue
        identity = row['entity'], row['class_id'], row['serial']
        if all(lifetime.present(tick, identity) for tick in (CLEAR, SAMPLE, RESTORE)):
            probes.add(identity)
    io.require(probes == EXPECTED_PROBES, 'Both exact recorded probe generations required')
    args.out.mkdir()
    query = args.out/'temporary-resident-query.json'
    query.write_text(json.dumps(dict(queries=[
        dict(tick=tick, entity_id=e, class_id=c, serial=s, field_paths=[field_path])
        for tick in (CLEAR, SAMPLE, RESTORE) for e,c,s in sorted(probes)
    ])), encoding='utf8')

    def read(path):
        raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), str(path), str(query)], timeout=120)
        values = {}
        for row in json.loads(raw):
            key = (row['entity_id'], row['class_id'], row['serial'])
            match = re.fullmatch(r'U64\((\d+)\)', row['value'])
            io.require(key in probes and match and row['field_path'] == field_path
                       and row['field_name'].endswith(AMBIENT), 'Exact ambient texture field required')
            at = row['tick'], key
            value = int(match[1])
            io.require(at not in values or values[at] == value, 'Conflicting ambient texture readback')
            values[at] = value
        io.require(set(values) == {(t,k) for t in (CLEAR, SAMPLE, RESTORE) for k in probes},
                   'Complete ambient control readback required')
        return values

    old = read(args.demo)
    io.require(all(old[CLEAR,k] == old[SAMPLE,k] == old[RESTORE,k] != 0 for k in probes),
               'Original ambient handles must be populated and stable in the control window')
    schedule = args.out/'schedule.json'
    schedule.write_text(json.dumps(dict(writes=[
        dict(tick=t, entity_index=e, class_id=c, serial=s, field_path=field_path,
             value=dict(type='u64', value=0 if t == CLEAR else old[RESTORE,(e,c,s)]))
        for t in (CLEAR, RESTORE) for e,c,s in sorted(probes)
    ]), indent=2)+'\n', encoding='utf8')
    candidate = args.out/'ambient-control.dem'
    built = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                            source['path'], str(schedule), str(candidate)],
                           capture_output=True, text=True, timeout=180)
    (args.out/'writer.log').write_text(built.stdout+built.stderr, encoding='utf8')
    built.check_returncode()
    observed = read(candidate)
    io.require(all(observed[t,k] == (old[t,k] if t == RESTORE else 0) for t,k in old),
               'All probe textures must clear and restore on the selected labels')
    changed_frames, frame_count = check_envelope(args.demo, candidate, CLEAR)
    events = event_rows(args.demo)
    io.require(changed_frames == 2 and event_rows(candidate) == events,
               'Only the two intended packet envelopes may change and all events must match')
    verify = subprocess.run([str(reader), 'verify', str(candidate)], capture_output=True, timeout=180)
    (args.out/'verify.log').write_bytes(verify.stdout+verify.stderr)
    verify.check_returncode()
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source and io.pin(args.writer) == writer
               and io.pin(schema_reader['path']) == schema_reader, 'Ambient control input changed')
    result = dict(schema='r22-ambient-probe-control.v1', producer=io.pin(__file__), source=source,
                  candidate=pin_demo(candidate), writer=writer, schema_reader=schema_reader,
                  toolset=tools.receipt(), schedule=io.pin(schedule),
                  temporary_probe_query=io.pin(query), cleared_at=CLEAR, sample=SAMPLE, restored_at=RESTORE,
                  changed_packet_count=changed_frames, frame_count=frame_count,
                  exact_probe_generations=len(probes), resident_readbacks_per_demo=len(observed),
                  original_events_preserved=len(events), native_probe_unsetting_verified=False,
                  diagnostic_only=True)
    path = args.out/'result.json'
    path.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf8')
    print(json.dumps(dict(report=io.pin(path), probes=len(probes), candidate=result['candidate'])))


if __name__ == '__main__':
    main()
