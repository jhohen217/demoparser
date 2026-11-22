"""Carry a grounded locomotion restart through a verified release boundary."""

import argparse
import csv
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode
from .audit_locomotion_bank_transitions_v1 import ROLES
from .braking_blend_response_v1 import edit_blend, prepare as prepare_braking
from .build_phase_carry_window_v1 import audit_window, ordered_repair_checkpoints, shifted
from .build_r22_braking_probes_v1 import MAP_SHA256, WRITER_SHA256
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .collect_grounded_phase_windows_v1 import FADE_LOOKAHEAD, LOOKAHEAD, pose_row, steady_source_edge
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


PHASE_CYCLE = 65536
DEFAULT_CADENCE_DENOMINATOR = 3
FADED_CONTRIBUTION_LIMIT = Fraction(1, 8)


def relaxed_offsets(phases, offset, cadence_denominator=DEFAULT_CADENCE_DENOMINATOR, *, hold_ticks=0):
    """Keep the initial offset through hold_ticks, then smoothly rejoin recorded phase."""
    half_cycle = PHASE_CYCLE // 2
    signed = (offset + half_cycle) % PHASE_CYCLE - half_cycle
    io.require(phases and signed and type(cadence_denominator) is int and cadence_denominator >= 3
               and type(hold_ticks) is int and 0 <= hold_ticks < len(phases),
               'One nonzero cyclic phase correction and a cadence bound of one third or less required')
    # The cubic curve has slope at most 3/2. Set the horizon so the
    # instantaneous cadence adjustment stays within the requested bound.
    horizon = max(half_cycle, (3 * cadence_denominator * abs(signed) + 1) // 2)
    travelled = 0
    offsets = [signed]
    for index, (previous, phase) in enumerate(zip(phases, phases[1:]), 1):
        stride = (phase - previous) % PHASE_CYCLE
        io.require(0 < stride < 2048, 'A single advancing recorded phase is required')
        if index > hold_ticks:
            travelled += stride
        progress = Fraction(min(travelled, horizon), horizon)
        corrected = round(signed * (1 - progress) ** 2 * (1 + 2 * progress))
        io.require((offsets[-1] - corrected) * signed >= 0
                   and abs(corrected - offsets[-1]) <= (stride + cadence_denominator - 1) // cadence_denominator,
                   'Rounded phase correction exceeds cadence limit')
        offsets.append(corrected)
    return offsets, horizon


def ramped_rejoin_offsets(phases, offset, cadence_denominator, *, ramp_phase_counts=8192):
    """Ease a bounded correction in and out over the phase available before an action."""
    half_cycle = PHASE_CYCLE // 2
    signed = (offset + half_cycle) % PHASE_CYCLE - half_cycle
    strides = [(b-a) % PHASE_CYCLE for a, b in zip(phases, phases[1:])]
    distance = sum(strides)
    io.require(signed and type(cadence_denominator) is int and cadence_denominator >= 3
               and type(ramp_phase_counts) is int and ramp_phase_counts > 0 and distance >= 2*ramp_phase_counts and
               all(0 < step < 2048 for step in strides), 'Continuous pre-switch phase travel required')
    area = distance-ramp_phase_counts
    io.require(abs(signed)*cadence_denominator <= area, 'Pre-switch rejoin exceeds the cadence bound')

    travelled = 0
    offsets = [signed]
    for stride in strides:
        travelled += stride
        if travelled < ramp_phase_counts:
            integrated = Fraction(travelled**2, 2*ramp_phase_counts)
        elif distance-travelled < ramp_phase_counts:
            integrated = area-Fraction((distance-travelled)**2, 2*ramp_phase_counts)
        else:
            integrated = travelled-Fraction(ramp_phase_counts, 2)
        correction = round(signed * (1-integrated/area))
        io.require((offsets[-1]-correction)*signed >= 0 and
                   abs(offsets[-1]-correction) <= (stride+cadence_denominator-1)//cadence_denominator,
                   'Rounded pre-switch correction exceeds the cadence bound')
        offsets.append(correction)
    return offsets, distance


def phase_byte_writes(original, edited, previously_changed):
    """Restore any resident byte that was edited on the preceding publication."""
    changed = {index for index, (before, after) in enumerate(zip(original, edited, strict=True))
               if before != after}
    writes = [(index, edited[index]) for index in sorted(changed | previously_changed) if index < len(edited)]
    return writes, changed


def grounded_prefix(parsed, clips, context):
    topology, payload, _, fields = parsed
    roles = {i: match.groups() for i, name in clips.items() if (match := ROLES.fullmatch(name))}
    indices = tuple(roles)
    io.require(indices in ((0, 1), (0, 1, 3)), 'Expected one supported locomotion prefix')
    tasks = decode(topology, payload, context)['tasks']
    prefix = [(1, []), (1, []), (7, [0, 1])]
    if len(indices) == 3:
        prefix.extend([(1, []), (7, [2, 3])])
    io.require([(task['type_id'], task['dependencies']) for task in tasks[:len(prefix)]] == prefix
               and all(fields[f'task{i}.blend.has_mask']['raw'] == 0 for i in (2, 4) if i < len(prefix)),
               'Expected an unmasked locomotion prefix')
    names = list(roles.values())
    phase_fields = [fields[f'task{i}.sample.normalized_time_raw16'] for i in indices]
    io.require(len({bank for _, bank in names}) == 1 and any(direction != 'idle' for direction, _ in names)
               and all(field['width'] == 16 for field in phase_fields)
               and len({field['raw'] for field in phase_fields}) == 1, 'One marching phase and bank required')
    return phase_fields, names


def fading_prefix(parsed, clips, context):
    """Trace a shared locomotion clock through successive whole-body blends."""
    topology, payload, _, fields = parsed
    tasks = decode(topology, payload, context)['tasks']
    prefix_samples = (0, 1, 3) if (
        len(tasks) > 4 and tasks[3]['type_id'] == 1
        and tasks[4]['type_id'] == 7 and tasks[4]['dependencies'] == [2, 3]
    ) else (0, 1)
    phase_fields, names = grounded_prefix(
        parsed, {i: clips[i] for i in prefix_samples if i in clips}, context,
    )
    overlay, aim, snap = tasks[-3:]
    io.require(overlay['type_id'] == 8 and aim['type_id'] == 14 and snap['type_id'] == 5
               and aim['dependencies'] == [overlay['index']] and snap['dependencies'] == [aim['index']]
               and fields[f"task{overlay['index']}.blend.has_mask"]['raw'] == 1,
               'Expected masked weapon layer over a whole-body fade')
    base, upper = overlay['dependencies']
    if clips.get(upper) == 'breathing':
        # The independently sampled breathing layer sits above the weapon layer.
        overlay = tasks[base]
        io.require(overlay['type_id'] == 8 and fields[f"task{overlay['index']}.blend.has_mask"]['raw'] == 1,
                   'Expected a masked weapon layer below breathing')
        base, upper = overlay['dependencies']
    io.require(clips.get(upper) != 'breathing'
               and base > prefix_samples[-1] and upper in clips and upper not in prefix_samples,
               'Expected masked weapon layer over a whole-body fade')
    influence = {}
    for task in tasks[:base+1]:
        index = task['index']
        if task['type_id'] == 1:
            influence[index] = Fraction(int(index in prefix_samples))
            continue
        io.require(task['type_id'] == 7 and fields[f'task{index}.blend.has_mask']['raw'] == 0,
                   'Only unmasked blends may attenuate the outgoing locomotion branch')
        a, b = task['dependencies']
        weight = Fraction(fields[f'task{index}.blend.weight_raw8']['raw'], 255)
        influence[index] = (1-weight)*influence[a] + weight*influence[b]
    return (phase_fields, names), influence[base]


def carried_prefix(recipe, clips, context):
    # A valid gait prefix may feed a later blend into an authored planted pose.
    if any(name.startswith('planted_') for name in clips.values()):
        return fading_prefix(recipe, clips, context)
    try:
        return grounded_prefix(recipe, clips, context), Fraction(1)
    except ValueError:
        return fading_prefix(recipe, clips, context)


def held_at(weapon, tick, handoff):
    return handoff['weapon'] if handoff and tick >= handoff['tick'] else weapon


def fade_prefixes(recipes, context):
    """Carry to a verified fade-out, with the terminal recipe left unedited."""
    prefixes, fade = [], []
    for recipe, clips in recipes[:-1]:
        prefix, contribution = carried_prefix(recipe, clips, context)
        if contribution < 1 or fade:
            io.require(0 <= contribution < (fade[-1] if fade else 1),
                       'Outgoing locomotion contribution must decrease until removal')
            fade.append(contribution)
        prefixes.append(prefix)
    io.require(len(fade) >= 2 and fade[-1] <= FADED_CONTRIBUTION_LIMIT,
               'Outgoing locomotion must fade before its clock can be dropped')
    final, clips = recipes[-1]
    preceding_phase = prefixes[-1][0][0]['raw']
    bank = prefixes[-1][1][0][1]
    terminal_phases = [
        final[3][f'task{i}.sample.normalized_time_raw16']['raw']
        for i, name in clips.items() if (role := ROLES.fullmatch(name)) and role[2] == bank
    ]
    io.require(all(not 0 <= (phase-preceding_phase) % PHASE_CYCLE < 2048
                   for phase in terminal_phases), 'Outgoing phase clock is still present at release')
    return prefixes, fade


def planned_rows(path, parent, witness_ref, edge, stop, cadence_denominator, *, until_fade=False):
    plan_ref, plan = document(path)
    mode = 'fade' if until_fade else 'relax'
    io.require(plan['schema']=='grounded-phase-carry-plan.v1' and plan['demo']==parent
               and plan['source_witness']==witness_ref
               and plan.get('release_mode', 'relax') == mode
               and (until_fade or plan.get('cadence_denominator',DEFAULT_CADENCE_DENOMINATOR)==cadence_denominator),
               'Exact phase admission plan and matching release mode required')
    accepted, = [item for item in plan['rows'] if item['disposition']=='source_confirmed'
                 and (item['pawn'],item['serial'],item['first'])==(edge['pawn'],edge['serial'],edge['tick'])]
    io.require(accepted['rejoin']==stop, 'Requested end differs from confirmed release')
    handoff = accepted.get('weapon_switch')
    if handoff:
        from . import plan_grounded_phase_carries_v1 as planner
        io.require(plan['producer'] == io.pin(planner.__file__) and not until_fade
                   and edge['tick'] < handoff['tick'] <= stop-3 and 0 < handoff['weapon'] < 0xffffffff
                   and handoff['weapon'] != edge['source_active_weapon']
                   and accepted['source_verified_ticks'] == stop-edge['tick']+3
                   and len(handoff['source_cycle']) == 7
                   and planner.continuous_handoff_cycle(handoff['source_cycle']),
                   'Reviewed source-confirmed grounded weapon switch required')
    collection_ref, collection = document(plan['collection']['path'])
    io.require(collection_ref==plan['collection'] and collection['demo']==parent
               and collection['source_witness']==witness_ref, 'Exact projected pose windows required')
    window, = [item for item in collection['windows'] if item['edge']==edge]
    return ([pose_row(row) for row in window['rows'] if edge['tick']-2<=row['tick']<=stop],
            [plan_ref,collection_ref], handoff)


def source_cycle_admission(path, witness_ref, witness, edge):
    ref, proof = document(path)
    io.require(proof['schema'] == 'legacy-cycle-edge-census.v1' and proof['source_witness'] == witness_ref and
               proof['source'] == witness['source'] and proof['demo'] == witness['demo'],
               'Source-cycle proof is for a different conversion')
    matches = [r for r in proof['rows'] if (r['pawn'], r['serial'], r['tick']) ==
               (edge['pawn'], edge['serial'], edge['tick'])]
    io.require(len(matches) == 1, 'One source-cycle result for the exact pawn and label required')
    row = matches[0]
    io.require(row['status'] == 'continuous_source_cycle' and row['bank_pair'] == edge['banks'] and
               row['held_weapon'] == edge['source_active_weapon'] and row['converted_delta'] == edge['phase_delta'] and
               row['labels'] == list(range(edge['tick'] - 3, edge['tick'] + 4)),
               'Source cycle does not support carrying phase at this edge')
    return ref, row


def carry_clock(prefixes, edge):
    before_bank, after_bank = edge['banks']
    io.require([name for name, _ in prefixes[1][1]] == [name for name, _ in prefixes[2][1]] == edge['directions']
               and all(all(bank == (before_bank if i < 2 else after_bank) for _, bank in names)
                       for i, (_, names) in enumerate(prefixes)),
               'The same direction roles must cross one bank switch')
    phases = [fields[0]['raw'] for fields, _ in prefixes]
    stride = (phases[1]-phases[0]) % PHASE_CYCLE
    io.require(0 < stride < 2048 and abs(phases[2]-stride) <= 2 and
               all(0 < (current-last) % PHASE_CYCLE < 2048 for last, current in zip(phases[2:], phases[3:])),
               'One reset followed by a continuously advancing shared phase required')
    return phases, stride, (phases[1]+stride-phases[2]) % PHASE_CYCLE


def publications(rows, recipes, prefixes, offsets, *, edge, edit_stop, class_id, context,
                 braking=None, braking_path=None, braking_offsets=None, final_braking_extra=0):
    first, pawn, serial = edge['tick'], edge['pawn'], edge['serial']
    originals, targets, writes, changes = [], [], [], []
    previously_changed = set()
    for row, (recipe, _), (fields, names), correction in zip(
            rows[2:len(prefixes)], recipes[2:len(prefixes)], prefixes[2:], offsets, strict=True):
        tick = int(row['tick'])
        if tick == edit_stop:
            break
        topology, payload, _, _ = recipe
        if braking and tick >= braking['cut']:
            correction += braking_offsets.get(tick, final_braking_extra)
        edited, cells = shifted(recipe, fields, correction, context)
        if braking_path and tick in braking_path:
            edited, blend_changes = edit_blend(topology, edited, context, braking_path[tick])
            cells.extend(blend_changes)
        identity = dict(tick=tick, pawn=pawn, serial=serial, slot=int(row['slot']), topology=topology)
        originals.append(dict(identity, payload=payload))
        targets.append(dict(identity, payload=edited))
        changes.append(dict(tick=tick, sampler_count=len(names), phase_correction=correction, edits=cells))
        cells, previously_changed = phase_byte_writes(payload, edited, previously_changed)
        writes.extend(dict(tick=tick, entity_index=pawn, class_id=class_id, serial=serial,
                           field_path=[9,33,i], value=dict(type='u32', value=value)) for i, value in cells)
    restoration_index = edit_stop-first+2
    restored_row = rows[restoration_index]
    (topology, payload, _, _), _ = recipes[restoration_index]
    restored = dict(tick=edit_stop, pawn=pawn, serial=serial, slot=int(restored_row['slot']),
                    topology=topology, payload=payload)
    originals.append(restored)
    targets.append(restored)
    restore_cells, _ = phase_byte_writes(payload, payload, previously_changed)
    writes.extend(dict(tick=edit_stop, entity_index=pawn, class_id=class_id, serial=serial,
                       field_path=[9,33,i], value=dict(type='u32', value=value)) for i, value in restore_cells)
    return originals, targets, writes, changes, len(restore_cells)


def build(args):
    first, stop, pawn = args.first, args.stop, args.pawn
    braking_study = getattr(args, 'braking_study', None)
    pre_switch = getattr(args, 'rejoin_before_weapon_switch', False)
    fresh_directory(args.out)
    io.require(not braking_study or (args.until_fade and args.phase_plan and args.source_cycle_proof),
               'A braking study requires a source-confirmed fixed carry and authored release')
    io.require(not pre_switch or (args.relax_phase and args.phase_plan and args.source_cycle_proof),
               'Pre-switch rejoin requires a source-confirmed relaxed carry')
    extent = FADE_LOOKAHEAD if args.until_fade else LOOKAHEAD
    io.require(3 <= first < stop <= first+extent and 0 < pawn < 16384, 'One bounded grounded window required')
    parent, writer = pin_demo(args.demo), io.pin(args.writer)
    witness_ref, witness = document(args.source_witness)
    resource_ref, resources = io.document(DEFAULT_PROFILE)
    io.require(witness['schema'] == 'locomotion-source-edge-witness.2000948.v1'
               and witness['demo'] == parent and pin_demo(witness['source']['path']) == witness['source']
               and (writer['sha256'], resource_ref['sha256']) == (WRITER_SHA256, MAP_SHA256),
               'Exact paired source and tools required')
    edge, = [r for r in witness['rows'] if (r['pawn'], r['tick']) == (pawn, first)]
    io.require(steady_source_edge(edge),
               'Steady source motion and exact source-held weapon required at the restart')
    weapon, serial = edge['source_active_weapon'], edge['serial']
    mapping, tools = ResourceIndexMap(resources), Toolset()
    context = dict(mapping.context(2), recipe_version=2)
    classes, _ = class_and_packet_index(args.demo)
    class_id = classes['CCSPlayerPawn']
    checkpoint_ticks = ordered_repair_checkpoints(args.demo, first - 2, stop) if args.until_fade else ()
    if checkpoint_ticks:
        io.require(args.source_cycle_proof and args.phase_plan and
                   checkpoint_ticks == ordered_repair_checkpoints(witness['source']['path'], first - 2, stop),
                   'Checkpoint repair requires matching source snapshot order and phase admission')
    admission = []
    source_cycle = None
    if getattr(args, 'source_cycle_proof', None):
        proof_ref, observation = source_cycle_admission(args.source_cycle_proof, witness_ref, witness, edge)
        admission.append(proof_ref)
        source_cycle = dict(proof=proof_ref, observation=observation)
    args.out.mkdir()
    handoff = None
    if args.phase_plan:
        io.require(args.relax_phase or args.until_fade, 'A phase plan supplies a relaxed correction or authored release')
        rows, plan_admission, handoff = planned_rows(args.phase_plan, parent, witness_ref, edge, stop,
                                                     args.cadence_denominator, until_fade=args.until_fade)
        admission.extend(plan_admission)
        io.require(not handoff or source_cycle, 'Grounded weapon switch requires source cycle evidence at entry')
    else:
        export = args.out/'temporary-pose.csv'
        subprocess.run([str(tools.tool('demo-writer')), 'pose', parent['path'], '--entity', str(pawn),
                        '--from', str(first-2), '--to', str(stop), '--output', str(export)],
                       check=True, capture_output=True, timeout=240)
        with export.open(newline='', encoding='utf8') as stream:
            rows = list(csv.DictReader(stream))
    io.require([int(r['tick']) for r in rows] == list(range(first-2, stop+1))
               and all(r['life_state'] == '0'
                       and int(r['active_weapon_handle']) == held_at(weapon, int(r['tick']), handoff)
                       and int(r['flags']) & 1 for r in rows), 'Exact dense grounded held window required')
    io.require(not pre_switch or handoff, 'Pre-switch rejoin requires an admitted weapon switch')
    recipes = [read_recipe(row, mapping) for row in rows]
    _, final_clips = recipes[-1]
    planted_end = (final_clips.get(0, '').startswith('planted_')
                   and not any(ROLES.fullmatch(name) for name in final_clips.values()))
    io.require(args.relax_phase or planted_end or args.until_fade, 'Fixed carry requires a verified release')
    sampled_recipes = recipes[:-1] if planted_end or args.until_fade else recipes
    fade = None
    if args.until_fade:
        prefixes, contributions = fade_prefixes(recipes, context)
        # The original source must stay on the ground with the same held handle
        # through the entire experimental carry, not just at the bank edge.
        from .plan_grounded_phase_carries_v1 import confirm_source
        target = dict(disposition='shape_candidate', first=first, rejoin=stop, pawn=pawn, serial=serial,
                      weapon=weapon)
        schemareader = witness['schemareader']
        io.require(io.pin(schemareader['path']) == schemareader, 'Exact reviewed schema reader required')
        queries = confirm_source(tools, schemareader, dict(source=witness['source'], demo=parent),
                                 [target], args.out)
        io.require(target['disposition'] == 'source_confirmed', 'Release lacks exact source and version coverage')
        fade = dict(first=stop-len(contributions), release=stop, source_verified_ticks=target['source_verified_ticks'],
                    blend_contributions=[float(value) for value in contributions], queries=queries)
        admission.extend([schemareader, *queries.values()])
    else:
        prefixes = [grounded_prefix(parsed, clips, context) for parsed, clips in sampled_recipes]
    if handoff:
        index = handoff['tick']-first+2
        io.require(prefixes[index-1][1] == prefixes[index][1],
                   'Grounded locomotion roles changed at the held switch')
    phases, stride, offset = carry_clock(prefixes, edge)
    offsets = [offset] * (stop-first)
    relaxation = None
    edit_stop = stop
    if args.relax_phase:
        if pre_switch:
            release = handoff['tick']-2
            offsets, horizon = ramped_rejoin_offsets(phases[2:release-first+3], offset, args.cadence_denominator)
            offsets += [0]*(len(phases)-2-len(offsets))
        else:
            offsets, horizon = relaxed_offsets(phases[2:], offset, args.cadence_denominator)
        io.require(offsets[-1] == 0, 'Correction must rejoin the recorded phase in the grounded window')
        edit_stop = first + offsets.index(0)
        relaxation = dict(horizon_phase_counts=horizon, first_recorded_phase_tick=edit_stop,
                          peak_cadence_adjustment_numerator=1,
                          peak_cadence_adjustment_denominator=args.cadence_denominator)
        if pre_switch:
            relaxation.update(rejoin_before_weapon_switch=True, ramp_phase_counts=8192, deadline=release)
    braking, braking_path, braking_offsets, final_braking_extra = None, {}, {}, 0
    if braking_study:
        braking_path, braking_offsets, final_braking_extra, braking = prepare_braking(
            braking_study, witness, edge, recipes[2:], mapping)
        io.require(braking['restored_blend_at'] < fade['first'], 'Braking must precede the authored fade')
        admission.extend(braking[key] for key in ('study', 'selection', 'source_trace', 'comparison', 'plan',
                                                   'stock_native'))
    originals, targets, writes, changes, restore_count = publications(
        rows, recipes, prefixes, offsets, edge=edge, edit_stop=edit_stop, class_id=class_id,
        context=context, braking=braking, braking_path=braking_path, braking_offsets=braking_offsets,
        final_braking_extra=final_braking_extra)
    schedule, candidate = args.out/'schedule.json', args.out/'candidate.dem'
    schedule.write_text(json.dumps(dict(writes=writes), indent=2)+'\n', encoding='utf8')
    applied = subprocess.run([writer['path'], '--replace-existing-delta-writes', '--allow-create-writes',
                              parent['path'], str(schedule), str(candidate)], capture_output=True, timeout=360)
    (args.out/'writer.log').write_bytes(applied.stdout+applied.stderr)
    applied.check_returncode()
    output_ref = pin_demo(candidate)
    checks = audit_window(tools, args.demo, candidate, originals, targets, class_id, pawn, first, edit_stop,
                          args.out, verify_restoration=True, checkpoint_ticks=checkpoint_ticks)
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == parent and pin_demo(candidate) == output_ref
               and pin_demo(witness['source']['path']) == witness['source']
               and io.pin(args.source_witness) == witness_ref and io.pin(DEFAULT_PROFILE) == resource_ref
               and io.pin(args.writer) == writer and all(io.pin(ref['path'])==ref for ref in admission),
               'Grounded phase diagnostic inputs changed')
    result = dict(schema='grounded-bank-phase-carry-window.v1', producer=io.pin(__file__),
                  original=witness['source'], parent=parent, candidate=output_ref, source_witness=witness_ref,
                  pawn=pawn, serial=serial, weapon=weapon, first=first, stop=stop, phase_offset=offset,
                  phase_stride=stride, relaxation=relaxation, restored_publication=edit_stop,
                  restoration_writes=restore_count, changed_publications=changes, terminal_clip=final_clips[0],
                  writer=writer, resource_map=resource_ref, schedule=io.pin(schedule), checks=checks,
                  admission=admission, diagnostic_only=True)
    if fade is not None:
        result['fade_release'] = fade
    if checkpoint_ticks:
        result['checkpoints'] = checkpoint_ticks
    if source_cycle is not None:
        result['source_cycle'] = source_cycle
    if handoff:
        result['weapon_switch'] = handoff
    if braking is not None:
        result['braking'] = braking
    with (args.out/'result.json').open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(io.pin(args.out/'result.json'), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('demo', 'writer', 'source-witness', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    for name in ('pawn', 'first', 'stop'):
        parser.add_argument('--'+name, type=int, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--relax-phase', action='store_true')
    mode.add_argument('--until-fade', action='store_true', help='Diagnose constant cadence through an authored unmasked fade')
    parser.add_argument('--cadence-denominator', type=int, default=DEFAULT_CADENCE_DENOMINATOR,
                        help='The maximum correction rate as a reciprocal fraction of the recorded phase stride')
    parser.add_argument('--phase-plan', type=Path)
    parser.add_argument('--rejoin-before-weapon-switch', action='store_true',
                        help='Use a bounded ramp to restore recorded phase before the admitted switch')
    parser.add_argument('--source-cycle-proof', type=Path,
                        help='Require the exact original cycle to advance through the converted reset')
    parser.add_argument('--braking-study', type=Path, help='Use a matched stock braking study inside a fixed carry')
    build(parser.parse_args(argv))


if __name__ == '__main__':
    main()
