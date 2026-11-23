"""Retarget complete same-source body timelines to the installed asset-table layout."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .apply_bounded_timing_timeline_v1 import retire
from .audit_asset_resource_context_v1 import GRAPH, census, graph_resources
from .build_context3_body_diagnostic_v1 import mask_mapping
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, read_header, wire
from .numeric_report_io_v1 import document
from .retarget_task_context_v1 import retarget
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def bank(data, mapping, version, last):
    table = [mapping.resource_name(i, version) for i in range(mapping.context(version)['resource_count'])]
    history = census(data, {0, last})
    states = [e['state'] for e in history['events'] if e.get('name') == 'AnimAssetData']
    io.require(states, 'Recorded animation asset chronology required')
    bound = 0
    for rows in states:
        graphs = [row for row in rows if row['key'] == GRAPH]
        if not graphs:
            io.require(not bound, 'Bound worldmodel graph disappeared from the asset table')
            continue
        io.require(len(graphs) == 1 and graph_resources(bytes.fromhex(graphs[0]['userdata_hex']))[0] == table,
                   'Every observed worldmodel table must agree in exact index order')
        bound += 1
    io.require(bound and all(any(row['key'] == GRAPH for row in s['AnimAssetData']['rows'])
                            for s in history['as_of'].values()), 'Worldmodel asset bank is not active at the boundaries')
    return dict(ordered_resources=len(table), checked_graph_states=bound)


def typed_versions(tools, source, pawn, class_id, serial, labels, checkpoints, scratch):
    path = scratch / 'versions.json'
    query = dict(queries=[dict(tick=label, entity_id=pawn, class_id=class_id, serial=serial,
                               field_paths=[[9, 35], [9, 36], [9, 37]]) for label in labels])
    try:
        path.write_text(json.dumps(query, separators=(',', ':')), encoding='utf8')
        data = subprocess.check_output([str(tools.tool('audit-entity-fields')), source['path'], str(path)], timeout=240)
        values = {label: {} for label in labels}
        for row in json.loads(data):
            io.require((row['entity_id'], row['class_id'], row['serial']) == (pawn, class_id, serial),
                       'Recipe metadata lifetime differs')
            field = row['field_path'][1]; label = row['tick']; value = row['value']
            previous = values[label].setdefault(field, [])
            io.require(not previous or label in checkpoints, 'Unexpected duplicate recipe field observation')
            previous.append(value)
        return values
    finally:
        if path.exists():
            retire(path, scratch)


def signed(text):
    if not text.startswith('I32(') or not text.endswith(')'):
        raise ValueError('Missing signed recipe metadata')
    return int(text[4:-1])


def compile_actor(tools, source, identity, last, origin, full, mapping, masks, output):
    pawn, serial = identity['pawn'], identity['pawn_wire_handle'] >> 14
    states = Counter()
    examples = {}
    with TemporaryDirectory(prefix=f'pawn-{pawn}-', dir=output) as name:
        scratch = Path(name)
        path = scratch / 'pose.csv'
        try:
            subprocess.run([str(tools.tool('demo-writer')), 'pose', source['path'], '--entity', str(pawn),
                            '--from', '0', '--to', str(last), '--output', str(path)],
                           check=True, capture_output=True, timeout=240)
            observed = {}
            with path.open(newline='', encoding='utf8') as stream:
                for row in csv.DictReader(stream):
                    label = int(row['tick'])
                    io.require(label not in observed, 'Pose reader repeated a physical label')
                    observed[label] = row
        finally:
            if path.exists():
                retire(path, scratch)
        recipe_labels = [t for t, row in observed.items() if row['life_state'] == '0'
                         and row['topology_hex'] and int(row['payload_len'] or 0)]
        versions = typed_versions(tools, source, pawn, 38, serial, recipe_labels, full, scratch)
    records = []
    for label, row in observed.items():
        if row['life_state'] != '0':
            states['inactive'] += 1
            continue
        if label not in versions:
            states['empty' if not row['topology_hex'] and not int(row['payload_len'] or 0) else 'partial'] += 1
            continue
        try:
            context = versions[label]
            for field in (35, 36, 37):
                if field not in context or len(set(context[field])) != 1:
                    raise ValueError('Physical recipe metadata is ambiguous at a checkpoint')
            version, iteration, context_iteration = (signed(context[k][0]) for k in (35, 36, 37))
            topology = bytes.fromhex(row['topology_hex'])
            payload = bytes(int(row['b'+str(i)]) for i in range(int(row['payload_len'])))
            clock = int.from_bytes(payload[:4], 'little')
            if clock != origin + max(1, label):
                states['resident_from_prior_packet'] += 1
                continue
            converted = retarget(topology, payload, dict(mapping.context(2), recipe_version=version), mapping, masks)
            records.append(dict(label=label, server_tick=clock, active_slot=int(row['slot']),
                topology=topology.hex(), payload=converted['payload'].hex(),
                recipe_version=converted['context']['recipe_version'], graph_iteration=iteration,
                context_iteration=context_iteration, active_weapon=int(row['active_weapon_handle'] or 0),
                checkpoint_at_label=label in full))
            states['translated'] += 1
        except ValueError as error:
            reason = str(error)
            states['refused'] += 1
            item = examples.setdefault(reason, dict(count=0, first_label=label))
            item['count'] += 1
    path = output / f'pawn-{pawn}-{serial}.json.gz'
    with gzip.open(path, 'xt', compresslevel=5, encoding='utf8') as stream:
        json.dump(records, stream, separators=(',', ':'))
    return dict(pawn=pawn, serial=serial, counts=states, refusal_reasons=examples, timeline=io.pin(path),
                first=records[0]['label'] if records else None,
                last=records[-1]['label'] if records else None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('source-plan', 'body-witness', 'receiver', 'legacy-mask-witness', 'current-mask-witness', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    a = parser.parse_args(argv)
    fresh_directory(a.out)
    plan_ref, plan = document(a.source_plan)
    source, donor, receiver = pin_demo(plan['source']['path']), pin_demo(a.body_witness), pin_demo(a.receiver)
    io.require(plan['schema'] == 'source-derived-native-weapon-probe-windows.v1' and plan['source'] == source,
               'Exact original roster plan required')
    last = plan['source_last_packet_label']
    roster = plan['roster']
    io.require(len(roster) == len({a['pawn'] for a in roster}) == 10, 'Unique original pawn roster required')
    events = event_rows(Path(source['path']))
    io.require(events == event_rows(a.body_witness) == event_rows(a.receiver), 'Same-source events differ')
    refs, index = io.document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(index)
    mapping.reference = refs
    masks, mask_proof = mask_mapping(a.legacy_mask_witness, a.current_mask_witness, mapping)
    d = a.body_witness.read_bytes()
    c = a.receiver.read_bytes()
    donor_ref = bank(d, mapping, 2, last)
    receiver_ref = bank(c, mapping, 65539, last)
    donor_full = {f[2] for f in wire.frames(d) if f[1] & ~64 == 13}
    receiver_full = {f[2] for f in wire.frames(c) if f[1] & ~64 == 13}
    origin = read_header(a.body_witness)[15]
    io.require(donor_full == receiver_full and origin == read_header(a.receiver)[15],
               'Body witness and receiver checkpoint or simulation clock differs')
    del d, c
    a.out.mkdir()
    tools = Toolset()
    with ThreadPoolExecutor(max_workers=3) as workers:
        actors = list(workers.map(lambda actor: compile_actor(tools, donor, actor, last, origin,
                      donor_full, mapping, masks, a.out), roster))
    tools.check_unchanged()
    io.require(all(pin_demo(x['path']) == x for x in (source, donor, receiver)) and io.pin(a.source_plan) == plan_ref,
               'Timeline input changed')
    totals = Counter()
    for actor in actors:
        totals.update(actor['counts'])
    result = dict(schema='compiled-current-body-timeline.v1', producer=io.pin(__file__), source_plan=plan_ref,
        source=source, donor=donor, receiver=receiver, source_events_exact=len(events),
        donor_asset_bank=donor_ref, receiver_asset_bank=receiver_ref, masks=mask_proof,
        checkpoints=sorted(donor_full), actors=actors, counts=totals, native_qualified=False)
    (a.out/'result.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
    print(json.dumps(totals))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
