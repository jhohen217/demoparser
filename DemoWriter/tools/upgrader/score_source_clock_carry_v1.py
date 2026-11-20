"""Measure the bank edge, the carry and the rejoin over one matched native pair."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document
from .score_r22_network_contact_v1 import label_rows, paired_run


def native(path, demo, plan, probe_ref):
    ref, run = paired_run(path, demo, 1)
    window, = run['running_windows']
    pause, = run['samples']
    return ref, native_case(run, plan['point'], pause, window, probe_ref)


def native_case(run, point, pause, window, probe_ref):
    actor, = pause['actors']
    weapon = actor['native_weapon_identity']
    io.require(run['weapon_probe_plan'] == probe_ref and window['paused_start_label'] == point['start'] and
               pause['actual_paused_console_label'] == point['start'] and pause['console_label_stable'] and
               pause['observer_target_bracketed'] and actor['source_wire_handle'] == point['pawn_wire_handle'] and
               actor['active_weapon_wire_handle'] == point['handle'] and
               weapon['values']['m_iItemDefinitionIndex'] == point['expected_item'] and
               weapon['values']['m_nSubclassID'] == point['subclass'], 'Exact paired native held state required')
    model = actor['weapon']['model_name']
    labels = set(range(point['start'] + 2, point['end'] + 1))
    return label_rows(window, labels, point['pawn_wire_handle'], point['handle'], weapon_model=model)


def summary(values):
    sorted_values = sorted(values)
    return dict(median=median(sorted_values), p95=sorted_values[math.ceil(.95 * len(sorted_values)) - 1],
                peak=sorted_values[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('plan', 'edit', 'base', 'variant', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--edited-probe', type=Path)
    args = parser.parse_args()
    plan_ref, plan = document(args.plan)
    edit_ref, edit = document(args.edit)
    base_probe, _ = document(args.plan.with_name('base-probe.json'))
    edited_probe, changed = document(args.edited_probe or args.plan.with_name('edited-probe.json'))
    io.require(changed['carry'] == edit_ref and changed['source_probe'] == base_probe and
               edit['parent'] == plan['parent'] and changed['paired_plan'] == plan_ref, 'Exact paired probe lineage required')
    base_ref, base = native(args.base, edit['parent'], plan, base_probe)
    edited_ref, edited = native(args.variant, edit['candidate'], plan, edited_probe)
    io.require(base.keys() == edited.keys(), 'Incomparable observed labels')
    first, stop = plan['first'], plan['stop']
    rows = []
    for tick in sorted(base):
        a, b = base[tick], edited[tick]
        io.require(all(a[k] == b[k] for k in ('weapon_model', 'pawn_model', 'bone_order_sha256', 'pawn_root')),
                   'Phase-only native test changed root, rig or weapon')
        before, after = (row['label_boundary']['root_relative_max_joint_step'] for row in (a, b))
        ankles = max(math.dist(a['gait_joint_positions'][joint]['root_relative'],
                               b['gait_joint_positions'][joint]['root_relative']) for joint in ('ankle_L', 'ankle_R'))
        rows.append(dict(tick=tick, baseline_step=before, carry_step=after, ankle_offset=ankles))
    phases = {}
    for name, start, end in (('prefix', min(base), first - 1), ('entry', first, first + 1),
                             ('carry', first + 2, stop - 2), ('rejoin', stop - 1, stop + 2),
                             ('post', stop + 3, max(base))):
        selected = [r for r in rows if start <= r['tick'] <= end]
        phases[name] = dict(first=start, last=end, baseline=summary(r['baseline_step'] for r in selected),
                            carry=summary(r['carry_step'] for r in selected),
                            max_ankle_offset=max(r['ankle_offset'] for r in selected))
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    result = dict(schema='source-clock-carry-native-comparison.v1', producer=io.pin(__file__), plan=plan_ref,
                  edit=edit_ref, baseline=base_ref, edited=edited_ref, phases=phases, rows=rows, world_root_equal=True,
                  frames_saved=0, candidate_qualified=False)
    with args.out.open('x', encoding='utf8') as file:
        json.dump(result, file, indent=2, allow_nan=False)
        file.write('\n')
    print(json.dumps(phases))


if __name__ == '__main__':
    main()
