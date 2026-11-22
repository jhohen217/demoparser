"""Reapply a native-tested gait repair to a byte-compatible receiver."""

import argparse
import json
from pathlib import Path
import subprocess

from .apply_grounded_fade_cohort_v1 import dump
from .build_phase_carry_window_v1 import changed_frames
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document
from .reapply_verified_body_phase_v1 import verify_frames
from .score_grounded_weapon_switch_v1 import main as score_switch


GATES = {'full_coverage', 'switch', 'carry_p95', 'carry_peak', 'rejoin_peak',
         'same_world_root', 'attachment', 'after_rejoin'}


def resident_rows(tools, path, query, expected):
    raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), path, query['path']], timeout=180)
    io.require(len(raw) <= 8*1024**2, 'Bounded resident recipe proof required')
    rows = json.loads(raw)
    values = {(r['tick'], r['entity_id'], r['class_id'], r['serial'], tuple(r['field_path'])): r['value'] for r in rows}
    io.require(len(rows) == len(values) == expected, 'Exact resident recipe query coverage required')
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('build', 'native', 'source', 'receiver', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    edit_ref, edit = document(args.build)
    native_ref, native = document(args.native)
    source, receiver = pin_demo(args.source), pin_demo(args.receiver)
    prior, repaired = edit['parent'], edit['candidate']
    io.require(edit['schema'] == 'grounded-bank-phase-carry-window.v1' and edit.get('weapon_switch')
               and edit['original'] == source and edit['checks']['all_target_bytes_slots_topologies_resident_verified']
               and native['schema'] == 'grounded-weapon-switch-native-comparison.v1'
               and native['producer'] == io.pin(score_switch.__code__.co_filename) and native['edit'] == edit_ref
               and native['passes_paired_screen'] is True and native['checks'].keys() == GATES
               and all(v is True for v in native['checks'].values()),
               'The exact source and complete paired native switch pass are required')
    io.require(all(pin_demo(info['path']) == info for info in (prior, repaired)),
               'Tested body repair inputs have changed')
    schedule = edit['schedule']
    writer = edit['writer']
    io.require(io.pin(schedule['path']) == schedule and io.pin(writer['path']) == writer,
               'The tested repair schedule or writer has changed')
    targets = changed_frames(prior['path'], repaired['path'])
    first, stop = edit['first'], edit['restored_publication']
    expected = [(7, tick) for tick in range(first, stop)]
    io.require(targets in (expected, [*expected, (7, stop)]), 'Unexpected tested repair packet range')
    count = verify_frames(prior['path'], repaired['path'], receiver['path'], set(targets))
    tools = Toolset()
    expected_fields = edit['checks']['resident']
    for role in ('base', 'edited'):
        query = expected_fields[role]['query']
        io.require(io.pin(query['path']) == query, 'Tested resident query changed')
    query = expected_fields['base']['query']
    fields = expected_fields['base']['fields']
    io.require(resident_rows(tools, prior['path'], query, fields) ==
               resident_rows(tools, receiver['path'], query, fields), 'Receiver has different resident body recipes')
    args.out.mkdir()
    output = args.out/'candidate.dem'
    written = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                              receiver['path'], schedule['path'], str(output)], capture_output=True, timeout=360)
    log = args.out/'writer.log'
    log.write_bytes(written.stdout + written.stderr)
    written.check_returncode()
    verify_frames(prior['path'], repaired['path'], receiver['path'], set(targets), output)
    query = expected_fields['edited']['query']
    fields = expected_fields['edited']['fields']
    io.require(resident_rows(tools, repaired['path'], query, fields) ==
               resident_rows(tools, str(output), query, fields), 'Receiver produced different resident body recipes')
    events = event_rows(Path(source['path']))
    tools.check_unchanged()
    io.require(len(events) == edit['checks']['events_preserved'] and event_rows(output) == events
               and all(io.pin(info['path']) == info for info in (edit_ref, native_ref, schedule, writer))
               and all(pin_demo(info['path']) == info for info in (prior, repaired, source, receiver)),
               'Repair inputs or recorded events changed')
    print(dump(args.out/'receipt.json', dict(schema='verified-weapon-switch-reapplication.v1',
        producer=io.pin(__file__), source=source, input=receiver, output=pin_demo(output),
        build=edit_ref, native=native_ref, schedule=schedule, changed_frames=targets, frame_count=count,
        events_preserved=len(events), writer_log=io.pin(log), target_native_qualified=False, promoted=False)))
    return 0
