"""Compare rebuilt Aim axes against explicit source input roles and times."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .source_aim_values_v1 import source_angles
from .source_state_deltas_v1 import expand, verify


def states(ref, clocks):
    actual, actor = document(Path(ref['path']))
    io.require(actual == ref, 'Exact actor catalog required')
    verify(actor['records'], clocks, actor['source_digest'], actor['samples'])
    return actor['actor'], {tick: values for _, tick, values in expand(actor['records'], clocks)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('recipe-audit', 'out'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    audit_ref, audit = document(args.recipe_audit)
    encoded_ref, encoded = document(Path(audit['encoded']['path']))
    original_ref, original = document(Path(audit['original']['path']))
    rebuild_ref, rebuild = document(Path(audit['rebuild']['path']))
    io.require((encoded_ref, original_ref, rebuild_ref) == (audit['encoded'], audit['original'], audit['rebuild'])
               and audit['all_living_recipes_byte_exact'], 'Checked recipe/source roles required')
    demo = audit['demo']
    io.require(pin_demo(demo['path']) == demo, 'Demo changed')
    tools = Toolset()
    clocks = [(row['label'], row['server_tick']) for row in encoded['clock']]
    tick_for_label = dict(clocks)
    originals = {row['actor']['pawn_wire']: row['catalog'] for row in original['actors']}
    recipe_digests = {row['actor']['pawn_wire']: row['living_recipe_digest'] for row in audit['actors']}
    offsets = ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1))
    offset_keys = [f'eye{eye:+d}_body{body:+d}' for eye, body in offsets]
    counts = Counter()
    scores = {name: Counter() for name in ['effective', 'original_body', *offset_keys]}
    mismatch_groups = Counter()
    recoil_age = Counter()
    cache_inputs = Counter()
    actors = []
    args.out.mkdir()
    raw = args.out / 'temporary-pose.csv'
    for entry in encoded['actors']:
        actor = entry['actor']
        handle, pawn = actor['pawn_wire'], actor['pawn']
        old_actor, old = states(originals[handle], clocks)
        new_actor, new = states(entry['catalog'], clocks)
        io.require(actor == old_actor == new_actor, 'Exact pawn generation required')
        argv = [str(tools.tool('demo-writer')), 'pose', demo['path'], '--entity', str(pawn), '--from', '1',
                '--to', str(clocks[-1][0]), '--output', str(raw)]
        subprocess.run(argv, check=True, capture_output=True, timeout=180)
        digest = hashlib.sha256()
        actor_counts = Counter()
        examples = []
        with raw.open(newline='') as stream:
            for row in csv.DictReader(stream):
                if row['life_state'] != '0':
                    continue
                label = int(row['tick'])
                tick = tick_for_label[label]
                topology = bytes.fromhex(row['topology_hex'])
                payload = bytes(int(row['b' + str(i)]) for i in range(int(row['payload_len'])))
                digest.update(struct.pack('<iI', label, len(payload)) + topology + payload)
                recipe = decode(topology, payload, rebuild['context'])
                fields = {field['name']: field['raw'] for field in recipe['payload']['fields']}
                aims = [task['index'] for task in recipe['tasks'] if task['type_id'] == 14]
                actor_counts['living'] += 1
                for task in recipe['tasks']:
                    if task['type_id'] in (0, 6):
                        cache_id = fields[f"task{task['index']}.cached_pose.cache_id_raw6"]
                        cache_inputs[f"type{task['type_id']}_id{cache_id}"] += 1
                if len(aims) == 1:
                    weight = fields[f'task{aims[0]}.aim.member80.raw8']
                    cache_inputs['aim_weight255' if weight == 255 else 'aim_weight_below255'] += 1
                if len(aims) != 1 or new[tick]['effective_aim'] is None or new[tick]['body_rotation'][::2] != [0, 0]:
                    actor_counts['outside_axis_domain'] += 1
                    continue
                io.require(fields['header'] == tick, 'Source/recipe clock changed')
                prefix = f'task{aims[0]}.aim.'
                observed = [fields[prefix + f'member{axis}.raw16'] for axis in (74, 78)]
                body = new[tick]['body_rotation']
                source = old[tick]
                eye = source['m_angEyeAngles']
                trials = {'effective': source_angles(new[tick]['effective_aim'], body)}
                original_body = old[tick]['m_angRotation']
                if original_body[::2] == [0, 0]:
                    trials['original_body'] = source_angles(eye, original_body)
                for key, (ed, bd) in zip(offset_keys, offsets, strict=True):
                    if tick + ed not in old or tick + bd not in new:
                        continue
                    source_eye = old[tick + ed]
                    source_body = new[tick + bd]['body_rotation']
                    if source_eye['m_lifeState'] == 0 and source_body[::2] == [0, 0]:
                        trials[key] = source_angles(source_eye['m_angEyeAngles'], source_body)
                errors = {}
                for key, predicted in trials.items():
                    error = [predicted[f'member{axis}_raw16'] - found for axis, found in zip((74, 78), observed, strict=True)]
                    errors[key] = error
                    counts_this = scores[key]
                    counts_this['rows'] += 1
                    counts_this['yaw_within_one'] += abs(error[0]) <= 1
                    counts_this['pitch_within_one'] += abs(error[1]) <= 1
                    counts_this['pair_within_one'] += max(map(abs, error)) <= 1
                same_tick = errors['eye+0_body+0']
                punch_tick = source['m_aimPunchTickBase']
                view_tick = source['m_nCsViewPunchAngleTick']
                for name, origin in [('aim', punch_tick), ('view', view_tick)]:
                    age = tick - origin if origin is not None else None
                    bucket = ('missing' if age is None else 'future' if age < 0
                              else '0_7' if age < 8 else '8_31' if age < 32
                              else '32_63' if age < 64 else '64_127' if age < 128 else '128_plus')
                    recoil_age[f'{name}_{bucket}_rows'] += 1
                    recoil_age[f'{name}_{bucket}_pitch_mismatch'] += abs(same_tick[1]) > 1
                if max(map(abs, same_tick)) <= 1:
                    continue
                actor_counts['same_tick_pair_mismatches'] += 1
                category = fields[prefix + 'member97.raw3']
                weapon_type = fields[prefix + 'member98.raw5']
                mismatch_groups[f'category{category}_type{weapon_type}'] += 1
                for key, error in errors.items():
                    scores[key]['pair_within_one_in_same_tick_mismatch_cohort'] += max(map(abs, error)) <= 1
                if len(examples) < 16:
                    examples.append(dict(label=label, tick=tick, observed=observed, eye=eye, body=body,
                                         original_body=original_body, errors=errors,
                                         category=category, weapon_type=weapon_type,
                                         aim_punch=source['m_aimPunchAngle'], aim_punch_tick=punch_tick,
                                         view_punch=source['m_vecCsViewPunchAngle'], view_punch_tick=view_tick))
        io.require(digest.hexdigest().upper() == recipe_digests[handle], 'Living recipe bytes changed')
        counts.update(actor_counts)
        actors.append(dict(actor=actor, counts=dict(actor_counts), examples=examples))
    tools.check_unchanged()
    io.require(pin_demo(demo['path']) == demo and io.pin(args.recipe_audit) == audit_ref, 'Inputs changed')
    result = dict(schema='continuous-aim-input-phase-audit.v1', producer=io.pin(__file__), recipe_audit=audit_ref,
                  demo=demo, counts=dict(counts), scores={key: dict(value) for key, value in scores.items()},
                  mismatch_groups=dict(mismatch_groups), recoil_age=dict(recoil_age),
                  cache_inputs=dict(cache_inputs), actors=actors, temporary_pose_export=io.pin(raw),
                  role='Fixed adjacent-tick and angle-role comparisons against existing EXE output. Only the published source clock is an admitted time. Adjacent roles are diagnostics.',
                  conversion_qualified=False)
    path = args.out / 'result.json'
    with path.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(dict(report=io.pin(path), counts=result['counts'], scores=result['scores'], groups=result['mismatch_groups'])))


if __name__ == '__main__':
    main()
