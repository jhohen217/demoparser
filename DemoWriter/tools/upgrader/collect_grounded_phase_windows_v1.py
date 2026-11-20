"""Collect only the pose rows around source-witnessed candidate bank switches."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_evidence_destination_2000947_v1 import pin as pin_export
from .numeric_report_io_v1 import document


LOOKAHEAD = 128
FADE_LOOKAHEAD = 384


def steady_source_edge(edge):
    speeds = edge['speed_64hz']
    return (edge['version'] == [2, 2] and edge['all_grounded'] and edge['held_stable']
            and not edge['has_source_sequence_change'] and not edge['has_nonzero_source_fixed_cycle']
            and len(speeds) == 6 and min(speeds) > 150 and max(speeds) - min(speeds) < .1)


def pose_row(observation):
    payload = bytes.fromhex(observation['payload'] or '')
    row = {key: observation[key] for key in ('tick','slot','life_state','flags','active_weapon_handle')}
    return dict(row, topology_hex=observation['topology'], payload_len=len(payload),
                **{f'b{i}': value for i,value in enumerate(payload)})


def collect_actor(demo, tools, out, pawn, edges, lookahead=LOOKAHEAD):
    """Export one actor once and project the requested windows in wire order."""
    export = out/f'pose-{pawn}.csv'
    first = min(edge['tick'] for edge in edges)
    last = max(edge['tick'] for edge in edges)
    subprocess.run([str(tools.tool('demo-writer')), 'pose', demo['path'], '--entity', str(pawn),
                    '--from', str(first-2), '--to', str(last+lookahead), '--output', str(export)],
                   check=True, capture_output=True, timeout=300)
    windows = {edge['tick']: [] for edge in edges}
    with export.open(newline='', encoding='utf8') as stream:
        for row in csv.DictReader(stream):
            label = int(row['tick'])
            matching = [tick for tick in windows if tick-2 <= label <= tick+lookahead]
            if not matching:
                continue
            cells = [row[f'b{i}'] for i in range(int(row['payload_len'] or '0'))]
            payload = bytes(map(int, cells)).hex() if cells and all(cells) else None
            observation = dict(tick=label, slot=row['slot'], topology=row['topology_hex'], payload=payload,
                               life_state=row['life_state'], flags=row['flags'],
                               active_weapon_handle=row['active_weapon_handle'])
            for tick in matching:
                windows[tick].append(observation)
    print(json.dumps(dict(pawn=pawn, windows=len(windows), retained_rows=sum(map(len, windows.values())))),
          flush=True)
    return [dict(edge=edge, rows=windows[edge['tick']]) for edge in edges], pin_export(export)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--source-witness', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--workers', choices=(1, 2), type=int, default=1)
    parser.add_argument('--lookahead', type=int, choices=(LOOKAHEAD, FADE_LOOKAHEAD), default=LOOKAHEAD)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    source_ref, witness = document(args.source_witness)
    demo = witness['demo']
    io.require(witness['schema'] == 'locomotion-source-edge-witness.2000948.v1'
               and pin_demo(demo['path']) == demo and pin_demo(witness['source']['path']) == witness['source'],
               'Exact source and converted bank-edge evidence required')
    actors = defaultdict(list)
    for edge in witness['rows']:
        if steady_source_edge(edge):
            actors[edge['pawn']].append(edge)
    io.require(actors, 'At least one steady grounded edge required')
    tools = Toolset()
    args.out.mkdir()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = [pool.submit(collect_actor, demo, tools, args.out, pawn, edges, args.lookahead)
                for pawn, edges in sorted(actors.items())]
        windows, exports = [], []
        for future in jobs:
            rows, export = future.result()
            windows.extend(rows)
            exports.append(export)
    tools.check_unchanged()
    io.require(pin_demo(demo['path']) == demo and pin_demo(witness['source']['path']) == witness['source']
               and io.pin(args.source_witness) == source_ref, 'Grounded collection inputs changed')
    result = dict(schema='grounded-phase-bank-windows.v1', producer=io.pin(__file__), source_witness=source_ref,
                  source=witness['source'], demo=demo, input_edges=len(witness['rows']),
                  toolset=tools.receipt(), lookahead=args.lookahead, windows=windows, temporary_exports=exports)
    path = args.out/'result.json'
    with path.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, separators=(',', ':'), allow_nan=False)
        stream.write('\n')
    print(io.pin(path), flush=True)


if __name__ == '__main__':
    main()
