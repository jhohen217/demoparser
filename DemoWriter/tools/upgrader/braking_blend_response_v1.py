"""Calibrate and build a short locomotion blend transition after a lateral stop."""

from fractions import Fraction
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .current_capture_2000938 import destination_dockcase_v1 as io
from .numeric_report_io_v1 import document


SAMPLES = (0, 1, 3)
BLENDS = (2, 4)
TOPOLOGY = bytes.fromhex('94211c88706402a272560e')
WALK_STRIDE = 1024
BRIDGE_TICKS = 10


def masses(weights):
    inner, outer = (Fraction(w, 255) for w in weights)
    return ((1 - inner) * (1 - outer), inner * (1 - outer), outer)


def quantize(values):
    a, b, c = values
    io.require(min(values) >= 0 and a + b + c == 1, 'Normalized blend masses required')
    return round(255 * b / (a + b)) if a + b else 0, round(255 * c)


def stock_profile(cut):
    response = cut['response']
    at = next((i for i, row in enumerate(response)
               if row['offset'] >= 0 and abs(row['velocity_xy'][0]) < 2), None)
    io.require(at is not None and at > 0 and len(response) >= at + 4,
               'Complete observed braking response required')
    preceding = response[at - 1]['recipe']
    first = [Path(s['resource']).stem for s in response[at]['recipe']['samplers'][:3]]
    run, = (clip for clip in first if clip.startswith('run_'))
    outgoing = 'walk_' + run[4:]
    common, = set(first) - {run, outgoing}
    idle = 'idle_' + run.rsplit('_', 1)[1]
    slots = [(outgoing, run, common)] * 2 + [(idle, outgoing, common)] * 2
    result = []
    for row, order in zip(response[at:at + 4], slots, strict=True):
        recipe = row['recipe']
        clips = [Path(s['resource']).stem for s in recipe['samplers'][:3]]
        io.require(row['label'] == response[at]['label'] + len(result) and
                   bytes.fromhex(recipe['topology']) == TOPOLOGY and set(clips) == set(order),
                   'Shared stock gait roles across four consecutive braking packets required')
        weight = dict(zip(clips, masses(recipe['blends'][f'task{i}.blend.weight_raw8'] for i in BLENDS),
                          strict=True))
        phase, = {s['phase'] for s in recipe['samplers'][:3]}
        previous, = {s['phase'] for s in preceding['samplers'][:3]}
        stride = (phase - previous) % 65536
        io.require(WALK_STRIDE <= stride <= 1320, 'Measured deceleration of the gait clock required')
        result.append((tuple(weight[clip] for clip in order), stride))
        preceding = recipe
    return result


def calibrate(controls):
    """Fit two observed controls and compare the third before editing the source."""
    io.require(len(controls) == 3, 'Two controls and one held-out control required')
    profiles = [stock_profile(control) for control in controls]
    first, held_out, last = profiles
    fitted = [
        (tuple((x + y) / 2 for x, y in zip(a, b, strict=True)), round(Fraction(s + t, 2)))
        for (a, s), (b, t) in zip(first, last, strict=True)
    ]
    weight_error = max(abs(p - q) for (p_weights, _), (q_weights, _) in zip(fitted, held_out, strict=True)
                       for p, q in zip(p_weights, q_weights, strict=True))
    stride_error = max(abs(s - t) for (_, s), (_, t) in zip(fitted, held_out, strict=True))
    io.require(weight_error <= Fraction(14, 100) and stride_error <= 8,
               'Held-out braking mass or stride exceeds the diagnostic calibration limit')
    return fitted, dict(training=[controls[i]['label'] for i in (0, 2)], held_out=controls[1]['label'],
                        maximum_mass_error=float(weight_error), maximum_stride_error=stride_error)


def role_index(parsed, mapping, task):
    return mapping.resource_name(parsed[3][f'task{task}.sample.resource_index']['raw'], 2)


def original_masses(parsed):
    return masses(parsed[3][f'task{i}.blend.weight_raw8']['raw'] for i in BLENDS)


def smooth(value):
    return value * value * (3 - 2 * value)


def build_response(profile, recipes, first, cut, mapping):
    """Build a three-sampler bridge using the previous and incoming clip directions."""
    start = cut - first
    window = recipes[start - 1:start + BRIDGE_TICKS + 1]
    io.require(start > 0 and len(window) == BRIDGE_TICKS + 2 and
               all(parsed[0] == TOPOLOGY and clips.get(5) == 'idle_awp' for parsed, clips in window),
               'Dense, same-topology AWP braking bridge required')
    previous, _ = window[0]
    incoming, _ = window[1]
    prior = [role_index(previous, mapping, i) for i in SAMPLES]
    idle, new_walk, common = (role_index(incoming, mapping, i) for i in SAMPLES)
    io.require(Path(idle).stem.startswith('idle_') and
               all(Path(clip).stem.startswith('walk_') for clip in (new_walk, common)) and
               common in prior and new_walk not in prior, 'One shared and one incoming walk direction required')
    outgoing_run = max((i for i, clip in enumerate(prior) if Path(clip).stem.startswith('run_')),
                       key=original_masses(previous).__getitem__)
    run = prior[outgoing_run]
    run_name = Path(run).name
    outgoing_walk = run.removesuffix(run_name) + 'walk_' + run_name[4:]
    io.require(new_walk != outgoing_walk and common != outgoing_walk,
               'Distinct outgoing, intermediate and incoming walk directions required')
    offsets, path, extra = {}, {}, 0
    for index, (parsed, _) in enumerate(window[1:], 0):
        io.require(tuple(role_index(parsed, mapping, i) for i in SAMPLES) == (idle, new_walk, common),
                   'Incoming direction layout changes before the verified bridge ends')
        before_phase = window[index][0][3]['task0.sample.normalized_time_raw16']['raw']
        after_phase = parsed[3]['task0.sample.normalized_time_raw16']['raw']
        io.require((after_phase - before_phase) % 65536 == WALK_STRIDE,
                   'The converted incoming walking clock must already be stable')
        if index < 4:
            value, stride = profile[index]
            order = (outgoing_walk, run, common) if index < 2 else (idle, outgoing_walk, common)
            extra += stride - WALK_STRIDE
        elif index <= 6:
            alpha = smooth(Fraction(index - 3, 3))
            idle_mass = (1 - alpha) * profile[3][0][0] + alpha * original_masses(parsed)[0]
            moving = (1 - alpha) * profile[3][0][1]
            order, value = (idle, outgoing_walk, common), (idle_mass, moving, 1 - idle_mass - moving)
        elif index < BRIDGE_TICKS:
            alpha = smooth(Fraction(index - 6, 4))
            idle_mass, incoming_mass, _ = original_masses(parsed)
            moving = alpha * incoming_mass
            order, value = (idle, new_walk, common), (idle_mass, moving, 1 - idle_mass - moving)
        else:
            break
        offsets[cut + index] = extra
        path[cut + index] = dict(clips=tuple(mapping.clip_index(clip, 2) for clip in order),
                                 weights=quantize(value), resource_names=order)
    return path, offsets, extra


def edit_blend(topology, payload, context, entry):
    recipe = decode(topology, payload, context)
    stream = recipe['payload']
    names = [f'task{i}.sample.resource_index' for i in SAMPLES] + [f'task{i}.blend.weight_raw8' for i in BLENDS]
    fields = {field['name']: field for field in stream['fields']}
    edits, mask = [], 0
    for name, raw in zip(names, (*entry['clips'], *entry['weights']), strict=True):
        field = fields[name]
        if field['raw'] != raw:
            edits.append(dict(field, after=raw))
            mask |= ((1 << field['width']) - 1) << field['offset']
            field['raw'] = raw
    changed = encode_fields(stream)
    delta = int.from_bytes(changed, 'little') ^ int.from_bytes(payload, 'little')
    io.require(len(changed) == len(payload) and not (delta & ~mask) and
               decode(topology, changed, context)['payload'] == stream,
               'Only the selected gait resources and weights may change')
    return changed, edits


def prepare(study_path, witness, edge, recipes, mapping):
    study_ref, study = document(study_path)
    selection_ref, selection = document(study['selection']['path'])
    trace_ref, trace = document(study['source_trace']['path'])
    comparison_ref, comparison = document(trace['comparison']['path'])
    plan_ref, plan = document(comparison['plan']['path'])
    native_ref, native = document(study['native']['path'])
    io.require(study['schema'] == 'stock-awp-braking-native-comparison.2000948.v1' and
               study['all_stock_labels_two_frames'] and selection['same_pawn_rig'] and
               selection_ref == study['selection'] and trace_ref == study['source_trace'] == selection['target']['trace']
               and native_ref == study['native'] and native['demo'] == selection['demo']
               and native['state'] == 'observations_collected' and not native['failures']
               and native['demo_prediction_control']['actual'] == native['frames_saved'] == 0
               and native['owned_process_closed'] and native['source_unchanged'] and native['runtime_unchanged']
               and trace['source'] == witness['source'] and trace['converted'] == witness['demo']
               and trace['comparison'] == comparison_ref and comparison['plan'] == plan_ref
               and (plan['pawn'], plan['first'], plan['point']['handle']) ==
               (edge['pawn'], edge['tick'], edge['source_active_weapon']),
               'Exact matched source and native stock braking evidence required')
    hit = trace['largest_named_joint_step_label']
    original, affected = (next(r for r in trace['rows'] if r['native_label'] == t) for t in (hit - 1, hit))
    cut = affected['source_label']
    vx, vy = original['source_xy_velocity']
    ox, oy = affected['source_xy_velocity']
    io.require(cut > edge['tick'] and hit == cut + 1 and vx >= 145 and abs(ox) < 2 and 25 <= oy <= 65
               and 0 < vy < 90 and original['source_eye'] == affected['source_eye']
               and original['source_body_yaw'] == affected['source_body_yaw'] and
               original['flags'] & affected['flags'] & 1 and not (original['walking'] or affected['walking']),
               'Source-observed stationary-view lateral braking cut required')
    controls = [cut for case in selection['cases'] for cut in case['cuts'] if cut['matched']]
    io.require([control['label'] for control in controls] == [row['cut'] for row in study['stock']],
               'Each fitted stock control must have exact native measurement')
    fitted, calibration = calibrate(controls)
    path, offsets, extra = build_response(fitted, recipes, edge['tick'], cut, mapping)
    evidence = dict(study=study_ref, selection=selection_ref, source_trace=trace_ref, cut=cut,
                    comparison=comparison_ref, plan=plan_ref, stock_native=native_ref,
                    restored_blend_at=cut + BRIDGE_TICKS, final_additional_phase=extra,
                    calibration=calibration, profile=[dict(masses=list(map(float, w)), stride=s) for w, s in fitted],
                    bridge=[dict(tick=t, weights=row['weights'], clips=row['resource_names'],
                                 additional_phase=offsets[t]) for t, row in path.items()])
    return path, offsets, extra, evidence
