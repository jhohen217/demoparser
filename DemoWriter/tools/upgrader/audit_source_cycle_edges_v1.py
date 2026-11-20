"""Measure source clock continuity across converted locomotion bank resets."""

import argparse
from collections import Counter, defaultdict
import json
import math
import mmap
from pathlib import Path
from statistics import median

from .apply_bounded_timing_timeline_v1 import payload
from .audit_legacy_locomotion_clock_v1 import PHASE, scalar
from .build_full_living_body_aim_pilot_v1 import wire
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import serializer_paths
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .stream_entity_audit_v1 import run


READER_SHA = '6D624C989C1A7E99E61B5575628122FD58B3BE79DD20ACEDB614CF3D2426ED51'
SOURCE_FIELDS = ('m_fFlags', 'm_hActiveWeapon', 'm_lifeState', 'm_iHealth')
BASE_SCHEMA = 'locomotion-source-edge-witness.2000948.v1'


def clean_packets(path):
    ordinary = Counter()
    checkpoints = set()
    header = None
    with Path(path).open('rb') as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        for frame in wire.frames(data):
            kind, tick = frame[1] & ~64, frame[2]
            if kind == 1:
                io.require(header is None, 'Multiple source headers')
                header = {n: value for n, _, value, _ in wire.fields(payload(frame))}
            elif kind == 7:
                ordinary[tick] += 1
            elif kind in (6, 13):
                checkpoints.add(tick)
    io.require(header is not None and header.get(2) == 14055 and header.get(13) == 10231,
               'Original 14055 protocol and 10231 header required')
    return {tick for tick, count in ordinary.items() if count == 1 and tick not in checkpoints}


def compare_edge(states, edge):
    tick = edge['tick']
    labels = list(range(tick - 3, tick + 4))
    identity = dict(pawn=edge['pawn'], serial=edge['serial'], tick=tick, bank_pair=edge['banks'],
                    converted_delta=edge['phase_delta'], held_weapon=edge['source_active_weapon'])
    fields = [states.get((label, edge['pawn'], edge['serial']), {}) for label in labels]
    names = {'phase', *SOURCE_FIELDS}
    if any(r.keys() != names or any(v is None for v in r.values()) for r in fields):
        return dict(identity, status='source_fields_missing')
    if any(not r['m_fFlags'] & 1 or r['m_lifeState'] != 0 or r['m_iHealth'] <= 0 or
           r['m_hActiveWeapon'] != edge['source_active_weapon'] for r in fields):
        return dict(identity, status='source_state_changed')
    phases = [r['phase'] for r in fields]
    if any(not math.isfinite(v) or not 0 <= v < 1 for v in phases):
        return dict(identity, status='outside_cyclic_phase_range', phases=phases)
    deltas = [(b - a) % 1 for a, b in zip(phases, phases[1:])]
    neighborhood = deltas[:2] + deltas[3:]
    rate = median(neighborhood)
    if not all(0 < d <= .05 for d in deltas):
        status = 'stalled_or_jumped'
    elif not all(rate / 2 <= d <= rate * 2 for d in deltas):
        status = 'cadence_changed'
    else:
        status = 'continuous_source_cycle'
    return dict(identity, status=status, labels=labels, phases=phases, deltas=deltas,
                edge_advance=deltas[2], neighbor_median=rate,
                wraps=[labels[i] for i in range(1, len(labels)) if phases[i] < phases[i - 1] and deltas[i - 1] <= .05])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--witness', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    witness_ref, witness = document(args.witness)
    io.require(witness['schema'] == BASE_SCHEMA and 0 < len(witness['rows']) <= 1024,
               'Bounded converted bank-edge census required')
    source = witness['source']
    io.require(pin_demo(source['path']) == source, 'Original source has changed')
    schema = witness['schemareader']
    io.require(io.pin(schema['path']) == schema, 'Source schema reader changed')
    reader = io.pin(io.SCRATCH / 'cargo-network-reader-v1/release/audit-ordinary-entity-fields-network-tables.exe')
    io.require(reader['sha256'] == READER_SHA, 'Reviewed ordinary-packet reader required')
    class_ids, _ = class_and_packet_index(source['path'])
    class_id = class_ids['CCSPlayerPawn']
    paths = serializer_paths(schema['path'], source['path'], 'CCSPlayerPawn', SOURCE_FIELDS)
    mapping = {tuple(path): name for name, path in paths.items()}
    io.require(PHASE not in mapping, 'Cyclic field aliases a state field')
    mapping[PHASE] = 'phase'
    labels = clean_packets(source['path'])
    admitted, outcomes, queries = [], [], set()
    for edge in witness['rows']:
        key = dict(pawn=edge['pawn'], serial=edge['serial'], tick=edge['tick'], bank_pair=edge['banks'])
        if not edge['all_grounded'] or not edge['held_stable']:
            outcomes.append(dict(key, status='outside_grounded_held_scope'))
            continue
        window = range(edge['tick'] - 3, edge['tick'] + 4)
        if not all(t in labels for t in window):
            outcomes.append(dict(key, status='packet_gap_or_checkpoint'))
            continue
        admitted.append(edge)
        queries.update((t, edge['pawn'], edge['serial']) for t in window)
    io.require(queries, 'No supported original ordinary labels in the edge census')
    args.out.mkdir()
    query = args.out / 'source-query.json'
    query.write_text(json.dumps(dict(queries=[dict(tick=t, entity_id=pawn, class_id=class_id, serial=serial,
                                                  field_paths=list(mapping))
                                               for t, pawn, serial in sorted(queries)])), encoding='utf8')
    states = defaultdict(dict)
    for row in run([reader['path'], source['path'], str(query)], args.out / 'reader.log', timeout=300):
        key = row['tick'], row['entity_id'], row['serial']
        name = mapping[tuple(row['field_path'])]
        io.require(key in queries and row['class_id'] == class_id and name not in states[key],
                   'Unexpected duplicate or unbound source cell')
        raw = row['value']
        if raw == '<absent/default>':
            value = None
        elif name == 'phase':
            io.require(row['field_name'].endswith('.m_PredFloatVariables'), 'Unexpected cyclic field name')
            value = scalar(raw, 'F32', float)
            io.require(math.isfinite(value), 'Non-finite source cycle')
        else:
            io.require(raw.startswith(('U32(', 'U64(', 'I32(')) and raw.endswith(')'), 'Unexpected source state type')
            value = int(raw[raw.index('(') + 1:-1])
        states[key][name] = value
    outcomes.extend(compare_edge(states, edge) for edge in admitted)
    io.require(len(outcomes) == len(witness['rows']) and pin_demo(source['path']) == source and
               io.pin(args.witness) == witness_ref and io.pin(reader['path']) == reader and io.pin(schema['path']) == schema,
               'Source clock census did not cover its sealed inputs')
    report = dict(schema='legacy-cycle-edge-census.v1', producer=io.pin(__file__), source_witness=witness_ref,
                  source=source, demo=witness['demo'], reader=reader, query=io.pin(query),
                  counts=Counter(entry['status'] for entry in outcomes),
                  rows=sorted(outcomes, key=lambda e: (e['pawn'], e['tick'])),
                  absolute_ag2_phase_qualified=False)
    with (args.out / 'result.json').open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write('\n')
    print(json.dumps(report['counts']))


if __name__ == '__main__':
    main()
