"""Extract the original cyclic animation field and packed foot-marker writes."""

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re
from statistics import median
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .plan_source_weapon_probes_v1 import class_and_packet_index


PHASE = (12, 29, 9)
FOOT = (12, 23, 0)
FLAGS = (9,)
NAMES = {PHASE: 'm_PredFloatVariables', FOOT: 'm_PredBoolVariables'}
MARKERS = (0x800, 0x1000)
PACKET_TICK = re.compile(r'^\s*tick (\d+)\s*$')
WRITE = re.compile(r'^\s*CCSPlayerPawn\.CBodyComponentBaseAnimGraph\.(\w+)\s+(.+?)\s+path (\[.*?\]) bits (\S+)$')


def physical_fields(text, first, last):
    current = None
    observed = defaultdict(dict)
    for line in text.splitlines():
        tick = PACKET_TICK.fullmatch(line)
        if tick:
            current = int(tick[1])
            continue
        field = WRITE.fullmatch(line)
        if field:
            path = tuple(json.loads(field[3]))
            if path not in NAMES:
                continue
            io.require(current is not None and first <= current <= last and NAMES[path] == field[1],
                       'Unexpected original physical field or label')
            io.require(path not in observed[current], 'Ambiguous repeated source write at the same label')
            observed[current][path] = (field[2], field[4])
    return observed


def scalar(value, kind, cast):
    io.require(value.startswith(kind + '(') and value.endswith(')'), 'Unexpected typed animation field')
    return cast(value[len(kind) + 1:-1])


def extract(tools, demo, pawn, serial, class_id, first, last, query):
    labels = list(range(first, last + 1))
    paths = (PHASE, FOOT, FLAGS)
    query.write_text(json.dumps(dict(queries=[dict(tick=t, entity_id=pawn, serial=serial, class_id=class_id,
                                                  field_paths=paths) for t in labels])), encoding='utf8')
    data = json.loads(subprocess.check_output([str(tools.tool('audit-entity-fields')), demo['path'], str(query)],
                                              timeout=180))
    states = defaultdict(dict)
    for row in data:
        label, path = row['tick'], tuple(row['field_path'])
        io.require((row['entity_id'], row['serial'], row['class_id']) == (pawn, serial, class_id) and
                   label in labels and path in paths and path not in states[label],
                   'Ambiguous original resident field or pawn generation')
        states[label][path] = row['value']
    io.require(set(states) == set(labels) and all(row.keys() == set(paths) for row in states.values()),
               'Continuous original animation field history required')
    raw = subprocess.check_output([str(tools.tool('demo-writer')), 'fields', demo['path'], '--entity', str(pawn),
                                   '--from', str(first), '--to', str(last), '--raw'], encoding='utf8', timeout=180)
    explicit = physical_fields(raw, first, last)
    rows = []
    for label in labels:
        fields = states[label]
        phase = scalar(fields[PHASE], 'F32', float)
        bits = scalar(fields[FOOT], 'U32', int)
        flags = scalar(fields[FLAGS], 'U32', int)
        io.require(math.isfinite(phase) and 0 <= bits <= 0xffffffff, 'Invalid original animation value')
        written = explicit[label]
        io.require(all(value == fields[path] for path, (value, _) in written.items()),
                   'Physical and resident values disagree')
        previous = rows[-1] if rows else None
        delta = ((phase - previous['phase']) % 1.) if previous and 0 <= phase < 1 and 0 <= previous['phase'] < 1 else None
        raised = bits & ~previous['foot_bits'] if previous and FOOT in written else 0
        rows.append(dict(tick=label, grounded=bool(flags & 1), phase=phase, delta=delta,
                         phase_write=written.get(PHASE, (None, None))[1], foot_bits=bits,
                         foot_write=written.get(FOOT, (None, None))[1], markers=[b for b in MARKERS if raised & b]))
    increments = [r['delta'] for r in rows if r['grounded'] and r['phase_write'] and r['delta'] is not None]
    return dict(pawn=pawn, serial=serial, first=first, last=last, source_query=io.pin(query), rows=rows,
                grounded_fresh_delta_count=len(increments), grounded_fresh_delta_median=median(increments) if increments else None,
                wraps=[b['tick'] for a, b in zip(rows, rows[1:]) if a['phase'] > b['phase'] and
                       b['delta'] is not None and b['delta'] < .125],
                marker_rises=[dict(tick=r['tick'], phase=r['phase'], markers=r['markers'], grounded=r['grounded'])
                              for r in rows if r['markers']])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--window', type=int, nargs=4, action='append', required=True,
                        metavar=('PAWN', 'SERIAL', 'FIRST', 'LAST'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    fresh_directory(args.out)
    demo = pin_demo(args.demo)
    io.require(demo['sha256'] == args.sha256 and 1 <= len(args.window) <= 12 and
               all(0 < pawn < 16384 and 0 <= serial < 1024 and 0 < first <= last < first + 512
                   for pawn, serial, first, last in args.window), 'Pinned original and bounded pawn windows required')
    classes, _ = class_and_packet_index(args.demo)
    tools = Toolset()
    args.out.mkdir()
    windows = [extract(tools, demo, pawn, serial, classes['CCSPlayerPawn'], first, last,
                       args.out / f'query-{i + 1}.json') for i, (pawn, serial, first, last) in enumerate(args.window)]
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == demo, 'Original source demo changed')
    report = dict(schema='legacy-locomotion-clock-audit.v1', producer=io.pin(__file__), source=demo,
                  windows=windows, absolute_ag2_phase_mapping_qualified=False)
    with (args.out / 'result.json').open('x', encoding='utf8') as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write('\n')


if __name__ == '__main__':
    main()
