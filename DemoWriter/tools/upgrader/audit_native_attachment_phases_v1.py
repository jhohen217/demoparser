"""Compare continuous native chase poses at matched stages of a weapon switch."""

import argparse
from math import ceil, dist, isfinite, sqrt
from pathlib import Path

from .apply_grounded_fade_cohort_v1 import dump
from .current_capture_2000938.destination_dockcase_v1 import SCRATCH, ordinary_path, pin, require
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .readonly_pose_metrics_v1 import conjugate, rotate, unit


CLIENT = 'AFE9CF1FFD9770831BEDB0E6FC51E3F217B77358B8B537539BA1A1CD38502493'


def stats(values):
    ordered = sorted(values)
    require(ordered and all(isfinite(x) and x >= 0 for x in ordered), 'Finite nonnegative measurements required')
    return dict(count=len(ordered), p95=ordered[ceil(.95 * len(ordered)) - 1], maximum=ordered[-1])


def phase_samples(samples, edge, knife, rifle):
    phases = {}
    switches = []
    held = knife
    for sample in samples:
        current = sample['held']
        require(current in (knife, rifle) and sample['item'] == (7 if current == rifle else 59),
                'Exact recorded knife or AK identity required')
        if current != held:
            switches.append(sample['label'] - edge)
            held = current
        require(len(switches) <= 2, 'Extra weapon switch in the measured window')
        phase = ('outgoing_knife', 'rifle_draw', 'knife_return')[len(switches)]
        if switches:
            require(sample['state'] == 11, 'Native weapon must be drawing in the incoming phase')
            age = (sample['clock_time'] - sample['stamp']) * 256
            require(isfinite(age) and abs(age - round(age)) < .0001, 'Exact native quarter-tick weapon age required')
            age = round(age)
        else:
            age = (sample['label'] - edge) * 4 + ((sample['frame'] - samples[0]['frame']) % 4)
        require((phase, age) not in phases, 'Duplicate draw phase or clock age')
        phases[phase, age] = sample
    require(len(switches) == 2, 'Both source switches must be observed')
    return phases, switches


def checked_window(path, role, prediction):
    ref, capture = document(path)
    require(capture['schema'].endswith('.2000950.v1') and capture['state'] == 'observations_collected'
            and capture['owned_process_closed'] and capture['alias_removed'] and capture['source_unchanged']
            and capture['runtime_unchanged'] and capture['adapter_sources_unchanged']
            and capture['frame_time_controls_restored'] and capture['demo_prediction_control_restored']
            and capture['process_exit_code'] == 0 and capture['frames_saved'] == capture['process_memory_writes']
            == capture['engine_function_calls'] == 0 and not capture['failures'] and not capture['dll_injection']
            and capture['fixed_frame_time'] == .00390625 and capture['modules']['client.dll']['sha256'] == CLIENT
            and capture['demo_prediction_control']['actual'] == prediction and pin_demo(capture['demo']['path']) == capture['demo'],
            'Exact current read-only capture and restored shutdown required')
    opening = capture['continuous_opening']
    require((opening['role'], opening['prediction']) == (role, prediction)
            and opening['entry']['stable_paused_label'] and opening['opening_barrier']['stable_paused_label'],
            'Expected native role, playback route and prediction required')
    if role == 'stock':
        require(capture['schema'] == 'owned-readonly-genuine-control-playback.2000950.v1',
                'Genuine SourceTV control required')
    samples = opening['samples']
    edge = opening['edge']
    require([x['label'] for x in samples] == [label for label in range(edge - 4, edge + 13) for _ in range(4)]
            and [x['frame'] for x in samples] == list(range(samples[0]['frame'], samples[0]['frame'] + 68)),
            'Four consecutive native phases at all 17 labels required')
    require(all(x['marker'] == 1 and x['render'] == {'pawn': 1, 'weapon': 1} for x in samples),
            'Enabled world components required')
    require(all(x['pawn_predictable'] == 0 for x in samples),
            'This chase comparison requires non-predicted pawns')
    return ref, opening, samples


def opened(path, role, prediction):
    ref, opening, samples = checked_window(path, role, prediction)
    edge = opening['edge']
    phases, switches = phase_samples(samples, edge, opening['expected_knife'], opening['expected_rifle'])
    return ref, opening['initial_models'], samples, phases, switches


def single_switch(samples, outgoing, incoming, items):
    require(outgoing != incoming and len(samples) >= 2 and samples[0]['held'] == outgoing,
            'Window must begin with the outgoing weapon')
    edge = None
    for index, sample in enumerate(samples):
        held = sample['held']
        require(held in (outgoing, incoming) and sample['item'] == items[held],
                'Unexpected weapon or item during the switch')
        if held == incoming and edge is None:
            edge = index
        require(edge is None or held == incoming, 'Outgoing weapon reappeared after the switch')
    require(edge is not None and edge >= 16 and len(samples) - edge >= 52 and
            samples[edge - 1]['label'] + 1 == samples[edge]['label'],
            'Need four complete lead-in labels and thirteen labels from the observed switch')
    return samples[edge]['label'], samples[edge - 16:edge + 52]


def settled_subunit(samples):
    # A single low frame can be followed by another visible detach during the draw.
    last = max((index for index, row in enumerate(samples) if row['attachment_distance'] >= 1), default=-1)
    return last + 1 if last + 1 < len(samples) else None


def joint_error(a, b):
    require(a['joints'].keys() == b['joints'].keys() and a['joints'], 'Matched named joints required')
    per_joint = {name: dist(row['root_relative'], b['joints'][name]['root_relative']) for name, row in a['joints'].items()}
    peak = max(per_joint, key=per_joint.__getitem__)
    return dict(joint=peak, maximum=per_joint[peak], rms=sqrt(sum(v * v for v in per_joint.values()) / len(per_joint)))


def local_offset(sample, point, origin):
    inverse = conjugate(unit(sample['pawn_quaternion']))
    return rotate(inverse, [value - base for value, base in zip(sample[point], sample[origin], strict=True)])


def attachment_error(a, b):
    return {
        metric: dist(local_offset(a, point, origin), local_offset(b, point, origin))
        for metric, point, origin in (
            ('anchor_error', 'anchor', 'pawn_root'),
            ('weapon_root_error', 'weapon_root', 'pawn_root'),
            ('attachment_vector_error', 'weapon_root', 'anchor'),
        )
    }


def sequence(samples):
    rows = []
    for before, after in zip(samples, samples[1:]):
        local = joint_error(before, after)
        rows.append(dict(label=after['label'], frame=after['frame'], item=after['item'], item_switch=before['item'] != after['item'],
                         root_step=dist(before['pawn_root'], after['pawn_root']), **local))
    return dict(joint_step=stats(row['maximum'] for row in rows), root_step=stats(row['root_step'] for row in rows),
                peak=max(rows, key=lambda row: row['maximum']), rows=rows)


def compare(candidate_path, stock_path, prediction):
    left_ref, left_models, left, left_phases, left_switches = opened(candidate_path, 'candidate', prediction)
    right_ref, right_models, right, right_phases, right_switches = opened(stock_path, 'stock', prediction)
    require(left_models == right_models, 'Matched player and weapon model resources required')
    comparisons = {}
    for action in ('outgoing_knife', 'rifle_draw', 'knife_return'):
        keys = sorted(k for k in left_phases.keys() & right_phases.keys() if k[0] == action)
        rows = []
        for key in keys:
            a, b = left_phases[key], right_phases[key]
            require((a['pawn_model'], a['weapon_model']) == (b['pawn_model'], b['weapon_model']),
                    'Matching model resources required at every paired age')
            local = joint_error(a, b)
            rows.append(dict(age=key[1], candidate_label=a['label'], stock_label=b['label'],
                             candidate_attachment=a['attachment_distance'], stock_attachment=b['attachment_distance'],
                             absolute_attachment_error=abs(a['attachment_distance'] - b['attachment_distance']),
                             root_error=dist(a['pawn_root'], b['pawn_root']), **local, **attachment_error(a, b)))
        require(rows, 'Both recordings need overlapping phases for ' + action)
        comparisons[action] = dict(
            candidate_attachment=stats(s['attachment_distance'] for k, s in left_phases.items() if k[0] == action),
            stock_attachment=stats(s['attachment_distance'] for k, s in right_phases.items() if k[0] == action),
            attachment_error=stats(row['absolute_attachment_error'] for row in rows),
            joint_rms_error=stats(row['rms'] for row in rows),
            root_relative_errors={
                metric: stats(row[metric] for row in rows)
                for metric in ('anchor_error', 'weapon_root_error', 'attachment_vector_error')
            },
            peak_attachment=max(rows, key=lambda row: row['absolute_attachment_error']), rows=rows)
    return dict(schema='native-chase-attachment-phases.2000950.v1', producer=pin(__file__), candidate=left_ref,
                stock=right_ref, cl_demo_predict=prediction, chase_pawn_predictable=0, models=left_models,
                candidate_switch_offsets=left_switches, stock_switch_offsets=right_switches,
                candidate_continuity=sequence(left), stock_continuity=sequence(right), phases=comparisons,
                native_pose_parity_qualified=False, renderer_submission_qualified=False, frames_saved=0, promoted=False)


def compare_plant_return(candidate_path, stock_path, prediction):
    left_ref, left_opening, left = checked_window(candidate_path, 'candidate', prediction)
    right_ref, right_opening, right = checked_window(stock_path, 'stock', prediction)
    models = left_opening['initial_models']
    require(models == right_opening['initial_models']
            and models[1:] == ['weapons/models/c4/weapon_c4.vmdl', 'weapons/models/awp/weapon_snip_awp.vmdl'],
            'Matched player, outgoing C4 and incoming AWP resources required')

    def align(opening, samples):
        c4, awp = opening['expected_knife'], opening['expected_rifle']
        return single_switch(samples, c4, awp, {c4: 49, awp: 9})

    left_edge, left = align(left_opening, left)
    right_edge, right = align(right_opening, right)
    rows = []
    for phase, (a, b) in enumerate(zip(left, right, strict=True), -16):
        require(a['label'] - left_edge == b['label'] - right_edge == phase // 4
                and a['item'] == b['item'] and a['pawn_model'] == b['pawn_model'] == models[0]
                and a['weapon_model'] == b['weapon_model'] == models[1 if phase < 0 else 2],
                'Mismatched resource, item or observed switch age')
        if phase >= 0:
            require(all(row['state'] == 11 and abs((row['clock_time'] - row['stamp']) * 256 - phase) < .0001
                        for row in (a, b)), 'AWP draw clocks must agree at every paired phase')
        rows.append(dict(quarter_ticks_from_equip=phase, candidate_label=a['label'], stock_label=b['label'],
                         item=a['item'], candidate_gap=a['attachment_distance'], stock_gap=b['attachment_distance'],
                         candidate_angle=a['attachment_angle'], stock_angle=b['attachment_angle'],
                         **joint_error(a, b), **attachment_error(a, b)))
    return dict(schema='native-chase-plant-return-phases.2000950.v1', producer=pin(__file__),
                candidate=left_ref, stock=right_ref, cl_demo_predict=prediction, models=models,
                observed_switch=dict(candidate=left_edge, stock=right_edge),
                pre_switch_gap=dict(candidate=stats(x['attachment_distance'] for x in left[:16]),
                                    stock=stats(x['attachment_distance'] for x in right[:16])),
                awp_draw_gap=dict(candidate=stats(x['attachment_distance'] for x in left[16:]),
                                  stock=stats(x['attachment_distance'] for x in right[16:])),
                sustained_subunit_gap_quarter_ticks=dict(candidate=settled_subunit(left[16:]),
                                                        stock=settled_subunit(right[16:])),
                candidate_continuity=sequence(left), stock_continuity=sequence(right), rows=rows,
                native_pose_parity_qualified=False, renderer_submission_qualified=False, frames_saved=0, promoted=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--stock', type=Path, required=True)
    parser.add_argument('--prediction', type=int, choices=(0, 1), required=True)
    parser.add_argument('--plant-return', action='store_true', help='Align a single C4-to-AWP switch at native equip')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    ordinary_path(args.out.parent, (SCRATCH,))
    audit = compare_plant_return if args.plant_return else compare
    result = audit(args.candidate, args.stock, args.prediction)
    print(dump(args.out, result))


if __name__ == '__main__':
    main()
