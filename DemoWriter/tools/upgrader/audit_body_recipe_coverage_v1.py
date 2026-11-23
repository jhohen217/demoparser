"""Measure body-recipe coverage and source crouch/draw edges across a legacy demo."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import event_rows
from .numeric_report_io_v1 import document


def switches(timeline, roster):
    """Index exact original knife-to-gun changes by pawn and incoming generation."""
    prior = {}
    edges = defaultdict(dict)
    with Path(timeline['path']).open(newline='', encoding='utf8') as stream:
        for row in csv.DictReader(stream):
            pawn, tick, handle = (int(row[k]) for k in ('pawn_entity', 'tick', 'handle'))
            if pawn not in roster:
                continue
            state = (handle, row['weapon_class'], row['resolution'])
            previous = prior.get(pawn)
            if previous and previous[0] < tick and previous[1][0] != handle:
                old_handle, old_class, old_resolution = previous[1]
                if (old_class == 'CKnife' and state[1].startswith('CWeapon')
                        and old_resolution == state[2] == 'exact_handle'):
                    edges[pawn][tick] = dict(tick=tick, incoming=handle, outgoing=old_handle,
                                             weapon_class=state[1])
            if previous and tick < previous[0]:
                raise ValueError('Source weapon timeline is out of order')
            prior[pawn] = tick, state
    return edges


def actor_coverage(reader, demo, scratch, pawn, last, draw_edges):
    path = scratch / f'pose-{pawn}.csv'
    reference = None
    try:
        subprocess.run([str(reader), 'pose', demo['path'], '--entity', str(pawn), '--from', '0',
                        '--to', str(last), '--output', str(path)], check=True, capture_output=True, timeout=240)
        counts = Counter()
        states = Counter()
        boundaries = []
        previous = None
        draw = None
        with path.open(newline='', encoding='utf8') as stream:
            for row in csv.DictReader(stream):
                tick = int(row['tick'])
                counts['rows'] += 1
                if previous and tick <= previous[0]:
                    raise ValueError('Pose rows are not strictly ordered')
                has_topology = bool(row['topology_hex'])
                size = int(row['payload_len'] or 0)
                flags, held = int(row['flags'] or 0), int(row['active_weapon_handle'] or 0)
                living = row['life_state'] == '0'
                duck = float(row['duck_amount'] or 0)
                if living:
                    counts['living'] += 1
                    category = ('complete' if has_topology and size else 'partial' if has_topology or size else 'empty')
                    states[category] += 1
                if tick in draw_edges:
                    draw = draw_edges[tick]
                if draw and (held != draw['incoming'] or tick - draw['tick'] > 12):
                    draw = None
                if (living and draw and not flags & 1 and duck == 1 and previous
                        and previous[0] + 1 == tick and previous[1] == 0):
                    boundaries.append(dict(label=tick, draw=draw, source_duck=duck,
                                           source_flags=flags, has_topology=has_topology, payload_bytes=size))
                previous = tick, duck
        reference = dict(pawn=pawn, rows=counts['rows'], living_rows=counts['living'],
                         recipe_states={k: states[k] for k in ('complete', 'partial', 'empty')},
                         crouches_during_knife_draw=boundaries)
    finally:
        if path.exists():
            retire(path, scratch)
    return reference


def scan(reader, demo, scratch, roster, last, draw_edges):
    with ThreadPoolExecutor(max_workers=2) as pool:
        threads = [pool.submit(actor_coverage, reader, demo, scratch, pawn, last, draw_edges[pawn])
                   for pawn in sorted(roster)]
        actors = [job.result() for job in threads]
    totals = Counter()
    for actor in actors:
        totals.update(actor['recipe_states'])
    return dict(demo=demo, actors=actors, recipe_states=dict(totals),
                observed_living_rows=sum(a['living_rows'] for a in actors))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--source-plan', required=True, type=Path)
    p.add_argument('--receiver', type=Path, required=True, action='append')
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args(argv)
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    io.require(not args.out.exists(), 'Fresh body coverage report required')
    plan_ref, plan = document(args.source_plan)
    io.require(plan['schema'] == 'source-derived-native-weapon-probe-windows.v1',
               'Exact original roster and source weapon timeline required')
    source = pin_demo(plan['source']['path'])
    timeline = plan['timeline']
    io.require(plan['source'] == source and io.pin(timeline['path']) == timeline, 'Source evidence changed')
    roster = {r['pawn']: r['pawn_wire_handle'] for r in plan['roster']}
    last = plan['source_last_packet_label']
    io.require(len(roster) == 10 and 0 < last < 1_000_000, 'Bounded source roster and packet extent required')
    original_events = event_rows(Path(source['path']))
    draw_edges = switches(timeline, roster)
    tools = Toolset()
    reader = tools.tool('demo-writer')
    receivers = [pin_demo(path) for path in args.receiver]
    io.require(all(event_rows(Path(r['path'])) == original_events for r in receivers),
               'Every receiver must preserve the exact source events')
    with TemporaryDirectory(prefix='body-coverage-', dir=args.out.parent) as name:
        scratch = Path(name)
        source_scan = scan(reader, source, scratch, roster, last, draw_edges)
        audits = [scan(reader, r, scratch, roster, last, draw_edges) for r in receivers]
    tools.check_unchanged()
    io.require(all(pin_demo(ref['path']) == ref for ref in [source, *receivers]), 'Demo changed during scanning')
    io.require(io.pin(plan_ref['path']) == plan_ref and io.pin(timeline['path']) == timeline,
               'Source plan changed during scanning')
    print(dump(args.out, dict(schema='body-recipe-coverage.v1', producer=io.pin(__file__),
        source=source_scan, receivers=audits, source_plan=plan_ref, source_events=len(original_events),
        source_knife_to_gun_switches=sum(len(edges) for edges in draw_edges.values()),
        temporary_pose_exports_retired=True, frames_saved=0, promoted=False)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
