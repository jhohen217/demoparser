"""Bind verified independent knife-to-AWP draw starts to the native probe schedule."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_capture_2000939.weapon_probe_schedule_2000943_v1 import select_points, source_plan_roster
from .demo_file_io_v1 import pin_demo
from .plan_source_weapon_probes_v1 import scalar


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ('held-plan', 'draw-audit', 'out'):
        parser.add_argument('--'+option, type=Path, required=True)
    args = parser.parse_args()
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    held_ref, held = io.document(args.held_plan)
    draw_ref, draw = io.document(args.draw_audit)
    build_ref, build = io.document(draw['construction']['path'])
    io.require(build_ref == draw['construction'] and draw['plan'] == held_ref
               and draw['source'] == held['source'] and build['parent'] == held['candidate']
               and draw['candidate'] == build['candidate'] and build['all_other_frames_byte_exact'],
               'Exact held and draw packet evidence required')
    roster, extent = source_plan_roster(held)
    prior_points = select_points(held, held['candidate'], roster, maximum_tick=extent)
    wanted = {sample['pawn'] for sample in draw['windows']}
    histories = defaultdict(list)
    with Path(held['timeline']['path']).open(newline='') as stream:
        for record in csv.DictReader(stream):
            pawn = int(record['pawn_entity'])
            if pawn in wanted:
                histories[pawn].append(record)
    starts = []
    names = {row['pawn']:row['player'] for row in held['roster']}
    for sample in draw['windows']:
        pawn, tick = sample['pawn'], sample['tick']
        first = sample['rows'][0]
        start = first['label']
        io.require(start == tick-8 and [row['label'] for row in sample['rows']] == list(range(start,tick+32))
                   and roster[pawn] == (sample['serial'] << 14)|pawn, 'Complete exact draw window required')
        active = max((row for row in histories[pawn] if int(row['tick']) <= start),
                     key=lambda row:int(row['tick']))
        io.require(active['weapon_class'] == 'CKnife' and active['resolution'] == 'exact_handle'
                   and int(active['handle']) == sample['previous_handle'], 'Verified outgoing knife required')
        state = {name:scalar(first['source_fields'][name]) for name in
                 ('m_iHealth','m_lifeState','m_fFlags','m_hActiveWeapon')}
        io.require(state['m_lifeState'] == 0 and state['m_hActiveWeapon'] == int(active['handle']),
                   'Living source pawn required at the knife start')
        starts.append(dict(tick=start, pawn=pawn, player=names[pawn], pawn_wire_handle=roster[pawn],
                           start=int(active['tick']), end=tick-1, handle=int(active['handle']),
                           weapon_class=active['weapon_class'], subclass=int(active['subclass_id']),
                           source_snapshot=state, candidate_snapshot=state))
    plan = dict(held, candidate=draw['candidate'], points=prior_points+starts,
                held_probe_plan=held_ref, draw_audit=draw_ref,
                running_starts=[row['tick'] for row in starts], producer=io.pin(__file__))
    io.require(pin_demo(plan['candidate']['path']) == plan['candidate'] and io.pin(args.draw_audit) == draw_ref
               and io.pin(args.held_plan) == held_ref and io.pin(build_ref['path']) == build_ref,
               'Plan inputs changed')
    select_points(plan, plan['candidate'], roster, maximum_tick=extent)
    with args.out.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(plan,stream,indent=2)
        stream.write('\n')
    print(json.dumps(dict(plan=io.pin(args.out), running_starts=plan['running_starts'])))


if __name__ == '__main__':
    main()
