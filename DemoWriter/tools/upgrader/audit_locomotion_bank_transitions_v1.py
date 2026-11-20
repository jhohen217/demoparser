"""Find contiguous same-direction locomotion bank switches in converted demos."""

import argparse
from collections import Counter, deque
import csv
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess

from .animtask_context_codec_2000943_v1 import DEPENDENCIES, Reader, decode, encode_fields
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap
from .timing_signal_deltas_v1 import expand_signals


ROLES = re.compile(r'(idle|(?:walk|run|crouch)_(?:n|ne|e|se|s|sw|w|nw))_(knife|pistol|rifle)')
SAMPLES = (0, 1, 3)


@lru_cache(maxsize=2048)
def locomotion_prefix(encoded):
    try:
        reader = Reader(bytes.fromhex(encoded))
        width = reader.take('count_bits', 4)
        if not 1 <= width <= 6 or reader.take('task_count', width) < 5:
            return False
        for kind, parents in ((1, ()), (1, ()), (7, (0, 1)), (1, ()), (7, (2, 3))):
            found = reader.take('kind', 5)
            if found != kind or tuple(reader.take('parent', width) for _ in range(DEPENDENCIES[kind])) != parents:
                return False
        return True
    except ValueError:
        return False


def sample(row, resource_roles, resource_width):
    if not locomotion_prefix(row['topology_hex']):
        return None
    # Only inspect the three structurally verified unmasked prefix samples.
    # Full codec round-trip and context checks are performed on retained edges.
    end = (32 + 3*(resource_width+16) + 18 + 7)//8
    if int(row['payload_len'] or 0) < end:
        return None
    word = int.from_bytes(bytes(int(row[f'b{i}']) for i in range(end)), 'little')
    at = 32
    parsed, phases, weights = [], [], []
    for index in SAMPLES:
        clip = (word >> at) & ((1 << resource_width)-1)
        at += resource_width
        role = resource_roles.get(clip)
        if role is None:
            return None
        parsed.append(role)
        phases.append((word >> at) & 65535)
        at += 16
        if index in (1, 3):
            if (word >> (at+8)) & 1:
                return None
            weights.append((word >> at) & 255)
            at += 9
    if len({bank for _, bank in parsed}) != 1 or all(direction == 'idle' for direction, _ in parsed):
        return None
    return dict(tick=int(row['tick']), topology=row['topology_hex'], slot=int(row['slot']),
                directions=[direction for direction, _ in parsed], bank=parsed[0][1], phase=phases, weights=weights,
                weapon=int(row['active_weapon_handle']), grounded=bool(int(row['flags'] or 0) & 1),
                duck_amount=float(row['duck_amount']) if row['duck_amount'] else None,
                position=[float(row[name]) if row[name] else None for name in ('body_x','body_y','body_z')])


def payload_bytes(row):
    return bytes(int(row[f'b{i}']) for i in range(int(row['payload_len'])))


def phase_steps(before, after):
    return [(b-a+32768) % 65536-32768 for a, b in zip(before['phase'], after['phase'], strict=True)]


def roundtrip(row, sampled, context, resource_roles):
    payload = payload_bytes(row)
    topology = bytes.fromhex(row['topology_hex'])
    recipe = decode(topology, payload, context)
    io.require(encode_fields(recipe['payload']) == payload and encode_fields(recipe['topology']) == topology,
               'Retained locomotion edge must round-trip through the full context codec')
    fields = {cell['name']: cell['raw'] for cell in recipe['payload']['fields']}
    io.require([fields[f'task{i}.sample.normalized_time_raw16'] for i in SAMPLES] == sampled['phase']
               and [resource_roles[fields[f'task{i}.sample.resource_index']]
                    for i in SAMPLES] == list(zip(sampled['directions'], [sampled['bank']]*3, strict=True))
               and [fields[f'task{i}.blend.weight_raw8'] for i in (2,4)] == sampled['weights'],
               'Retained locomotion edge does not match its verified prefix')


def audit_actor(export, source, context, choices):
    recent = deque(maxlen=3)
    counts, edges = Counter(), []
    with export.open(newline='', encoding='utf8') as stream:
        for row in csv.DictReader(stream):
            tick = int(row['tick'])
            if row['life_state'] != '0' or tick not in source:
                recent.clear()
                continue
            counts['source_and_candidate_living_pose_rows'] += 1
            current = sample(row, choices, context['resource_index_bits'])
            if current is None:
                recent.clear()
                continue
            counts['supported_locomotion_prefix_rows'] += 1
            if recent and recent[-1][0]['tick'] + 1 != tick:
                recent.clear()
            recent.append((current, row))
            if len(recent) < 2:
                continue
            before, before_raw = recent[-2]
            if current['bank'] == before['bank'] or current['directions'] != before['directions']:
                continue
            for sampled, raw in ((before,before_raw), (current,row)):
                roundtrip(raw, sampled, context, choices)
            handles = [source[t-1] for t in [tick, tick+1]]
            edge = dict(tick=tick, previous=before, current=current, source_handles=handles,
                        both_candidate_handles_match_source=handles == [before['weapon'], current['weapon']],
                        source_weapon_unchanged=handles[0] == handles[1],
                        phase_delta_signed=phase_steps(before, current),
                        previous_phase_stride=phase_steps(recent[0][0], before) if len(recent) == 3 else None)
            edges.append(edge)
    return counts, edges


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'signals', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    demo = pin_demo(args.demo)
    signals_ref, signals = document(args.signals)
    original = signals['source']
    io.require(signals['schema'] == 'legacy-timing-signals.v1' and signals['sparse_roundtrip_exact']
               and pin_demo(original['path']) == original, 'Exact original timing signals required')
    mapping_ref, raw_mapping = io.document(DEFAULT_PROFILE)
    mapping = ResourceIndexMap(raw_mapping)
    context = dict(mapping.context(2), recipe_version=2)
    choices = {}
    for index in range(context['resource_count']):
        match = ROLES.fullmatch(Path(mapping.resource_name(index, 2)).stem)
        if match:
            choices[index] = match.groups()
    labels = signals['observed_ticks']
    roster = signals['actors']
    io.require(len({row['actor']['pawn'] for row in roster}) == len(roster),
               'One timeline per selected source pawn required')
    tools = Toolset()
    reader = tools.tool('demo-writer')
    args.out.mkdir()
    total, transitions, actor_results = Counter(), [], []
    export = args.out/'temporary-pose.csv'
    for entry in roster:
        actor = entry['actor']
        ref, timeline = document(entry['signals']['path'])
        io.require(ref == entry['signals'] and timeline['actor'] == actor,
                   'Exact source actor timeline required')
        source = {row['tick']: row['handle'] for row in expand_signals(timeline['changes'], labels)
                  if row['pawn']['m_lifeState'] == 0 and row['pawn']['m_iHealth'] > 0}
        command = [str(reader), 'pose', demo['path'], '--entity', str(actor['pawn']),
                   '--from', str(labels[0]), '--to', str(labels[-1]), '--output', str(export)]
        subprocess.run(command, capture_output=True, check=True, timeout=300)
        counts, edges = audit_actor(export, source, context, choices)
        total.update(counts)
        transitions.extend(dict(pawn=actor['pawn'], pawn_wire=actor['pawn_wire'], **cell) for cell in edges)
        actor_results.append(dict(pawn=actor['pawn'], source_timeline=ref,
                                  source_living_ticks=len(source), counts=dict(counts), transitions=len(edges)))
        print(json.dumps(dict(pawn=actor['pawn'], counts=counts, transitions=len(edges))), flush=True)
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == demo and pin_demo(original['path']) == original
               and io.pin(DEFAULT_PROFILE) == mapping_ref and io.pin(args.signals) == signals_ref,
               'Bank census input changed')
    report = dict(schema='locomotion-bank-transition-census.v1', producer=io.pin(__file__),
                  demo=demo, source=original, timing_signals=signals_ref, resource_mapping=mapping_ref,
                  toolset=tools.receipt(), actor_results=actor_results, counts=dict(total), transitions=transitions,
                  temporary_export=str(export), recipe_context=2, native_pose_qualified=False,
                  limitations=['Same-direction knife, pistol and rifle changes within a supported three-sample unmasked locomotion prefix.',
                               'The scan uses the v2 resource interpretation. Confirm the recorded recipe version and original motion at retained edges before treating them as controls.'])
    dest = args.out/'result.json'
    with dest.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(dest), counts=total, transitions=len(transitions))))


if __name__ == '__main__':
    main()
