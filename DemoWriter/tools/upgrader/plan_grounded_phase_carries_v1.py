"""Find source-confirmed phase corrections through a rejoin or authored fade."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import median

from .audit_legacy_locomotion_clock_v1 import PHASE, scalar as animation_scalar
from .audit_source_cycle_edges_v1 import clean_packets
from .build_grounded_bank_phase_carry_v1 import (
    DEFAULT_CADENCE_DENOMINATOR, carried_prefix, fade_prefixes, grounded_prefix, held_at, relaxed_offsets,
)
from .build_r22_running_phase_carry_probe_v1 import read_recipe
from .collect_grounded_phase_windows_v1 import FADE_LOOKAHEAD, LOOKAHEAD, pose_row, steady_source_edge
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import scalar, serializer_paths
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .stream_entity_audit_v1 import run
from .task_resource_index_map_v2 import DEFAULT_PROFILE, ResourceIndexMap


def observe(window, mapping, cadence_denominator=DEFAULT_CADENCE_DENOMINATOR, *, until_fade=False,
            lookahead=LOOKAHEAD, hold_through=None, allow_weapon_switch=False):
    edge, rows = window['edge'], window['rows']
    first = edge['tick']
    outcome = dict(pawn=edge['pawn'], serial=edge['serial'], first=first, weapon=edge['source_active_weapon'],
                   bank_pair=edge['banks'])
    context = dict(mapping.context(2), recipe_version=2)
    phases, directions, recipes = [], [], []
    handoff = None
    barrier = 'lookahead_exhausted'
    for expected, row in zip(range(first-2, first+lookahead+1), rows):
        if row['tick'] != expected:
            barrier = 'pose_gap'
            break
        weapon = int(row['active_weapon_handle'] or 0)
        changed_weapon = weapon != held_at(outcome['weapon'], expected, handoff)
        if (row['life_state'] != '0' or not (int(row['flags'] or 0) & 1)
                or (changed_weapon and not (allow_weapon_switch and not until_fade
                                             and handoff is None and expected > first and 0 < weapon < 0xffffffff))):
            barrier = 'ground_or_weapon_changed'
            break
        if row['payload'] is None or not row['topology']:
            barrier = 'incomplete_recipe'
            break
        try:
            parsed, clips = read_recipe(pose_row(row), mapping)
            if until_fade:
                recipes.append((parsed, clips))
                (fields, roles), _ = carried_prefix(parsed, clips, context)
            else:
                fields, roles = grounded_prefix(parsed, clips, context)
        except ValueError:
            barrier = 'unsupported_recipe'
            break
        bank = edge['banks'][int(expected >= first)]
        if any(role_bank != bank for _, role_bank in roles):
            barrier = 'bank_changed'
            break
        phase = fields[0]['raw']
        if expected > first and not 0 < (phase-phases[-1]) % 65536 < 2048:
            barrier = 'additional_phase_discontinuity'
            break
        current_directions = [direction for direction, _ in roles]
        if changed_weapon:
            if current_directions != directions[-1]:
                barrier = 'locomotion_roles_changed_at_weapon_switch'
                break
            handoff = dict(tick=expected, weapon=weapon)
        phases.append(phase)
        directions.append(current_directions)
    if len(phases) < 3:
        return dict(outcome, disposition='unverified_bank_restart', barrier=barrier, observed=len(phases))
    stride = (phases[1]-phases[0]) % 65536
    if directions[1] != edge['directions'] or directions[2] != edge['directions'] or not (
            0 < stride < 2048 and abs(phases[2]-stride) <= 2):
        return dict(outcome, disposition='unverified_bank_restart', barrier=barrier, observed=len(phases))
    offset = (phases[1]+stride-phases[2]) % 65536
    if not offset:
        return dict(outcome, disposition='phase_already_continuous', barrier=barrier, observed=len(phases))
    if until_fade:
        # The terminal row must itself be a decoded, grounded, same-weapon recipe.
        # A gap or state change cannot silently turn into a release.
        result = dict(outcome, barrier=barrier, observed=len(phases))
        if len(recipes) != len(phases)+1:
            return dict(result, disposition='fade_release_unobserved')
        try:
            _, contributions = fade_prefixes(recipes, context)
        except ValueError as error:
            return dict(result, disposition='fade_release_unverified', reason=str(error))
        stop = first + len(phases) - 2
        return dict(result, disposition='shape_candidate', rejoin=stop, changed_ticks=stop-first,
                    phase_offset=(offset+32768) % 65536-32768, fade_first=stop-len(contributions),
                    fade_contributions=[float(value) for value in contributions])
    hold_ticks = 0
    if hold_through is not None:
        hold_ticks = hold_through-first
        io.require(not until_fade and hold_ticks>0, 'Expected a slowdown after the bank reset')
        outcome['hold_through'] = hold_through
        if hold_ticks >= len(phases)-2:
            return dict(outcome,disposition='slowdown_extent_unverified',barrier=barrier,observed=len(phases))
    offsets, horizon = relaxed_offsets(phases[2:], offset, cadence_denominator, hold_ticks=hold_ticks)
    result = dict(outcome, barrier=barrier, observed=len(phases), phase_offset=offsets[0],
                  horizon=horizon, last_phase_offset=offsets[-1])
    if offsets[-1]:
        return dict(result, disposition='insufficient_grounded_phase')
    stop = first + offsets.index(0)
    if handoff and handoff['tick'] <= stop:
        if handoff['tick'] + 3 > stop:
            return dict(result, disposition='insufficient_weapon_switch_readback')
        result['weapon_switch'] = handoff
    return dict(result, disposition='shape_candidate', rejoin=stop, changed_ticks=stop-first)


def slowdown_hold(path, source):
    ref, study = document(path)
    source_ref, trace = document(study['source']['path'])
    cut = trace['cut']
    samples = {r['tick']:r for r in trace['samples']}
    span = range(cut-8,cut+5)
    io.require(study['schema']=='stock-ak-slope-slowdown-selection.v1' and
               trace['schema']=='source-ak-slope-slowdown.v1' and source_ref==study['source'] and
               trace['source']==source and len(set(study['matched_labels']))>=3 and
               all(t in samples and samples[t]['flags']&1 and samples[t]['duck']==0 and
                   samples[t]['held']==samples[cut]['held'] and samples[t]['walking']==(t>=cut)
                   for t in span), 'Matched slowdown of the exact source demo required')
    return ref, (trace['pawn'],trace['serial']), cut-8, cut+4


def audit_fields(tools, demo, paths, rows, out, role):
    classes, packet_labels = class_and_packet_index(demo['path'])
    class_id = classes['CCSPlayerPawn']
    labels = set(packet_labels)
    requested = {(t, r['pawn'], r['serial']) for r in rows
                 for t in range(r['first']-2, r['rejoin']+1) if t in labels}
    query = out/f'{role}-query.json'
    mapping = {tuple(path):name for name, path in paths.items()}
    with query.open('x',encoding='utf8') as stream:
        json.dump(dict(queries=[dict(tick=t,entity_id=pawn,serial=serial,class_id=class_id,
                                     field_paths=list(paths.values()))
                                for t,pawn,serial in sorted(requested)]), stream, separators=(',',':'))
    values = defaultdict(dict)
    for row in run([str(tools.tool('audit-entity-fields')),demo['path'],str(query)],
                   out/f'{role}-reader.log',timeout=300):
        key = row['tick'], row['entity_id'], row['serial']
        name = mapping[tuple(row['field_path'])]
        raw = row['value']
        value = None
        if raw != '<absent/default>':
            value = animation_scalar(raw, 'F32', float) if name == 'legacy_cycle' else scalar(raw)
        io.require(key in requested and row['class_id']==class_id
                   and (name not in values[key] or values[key][name]==value),
                   'Unexpected or ambiguous exact-generation readback')
        values[key][name] = value
    return values, io.pin(query)


def continuous_handoff_cycle(phases):
    if len(phases) != 7 or not all(phase is not None and 0 <= phase < 1 for phase in phases):
        return False
    deltas = [(b-a) % 1 for a,b in zip(phases, phases[1:])]
    neighbor = median(deltas[:2] + deltas[3:])
    return all(0 < d <= .05 and neighbor/2 <= d <= neighbor*2 for d in deltas)


def confirm_source(tools, schemareader, collection, results, out):
    shaped = [r for r in results if r['disposition']=='shape_candidate']
    if not shaped:
        return {}
    names = ('m_fFlags','m_hActiveWeapon','m_lifeState','m_iHealth')
    original = collection['source']
    source_paths = serializer_paths(schemareader['path'], original['path'], 'CCSPlayerPawn', names)
    with_handoff = any('weapon_switch' in row for row in shaped)
    clean = clean_packets(original['path']) if with_handoff else None
    if with_handoff:
        source_paths['legacy_cycle'] = list(PHASE)
    source, source_ref = audit_fields(tools, original, source_paths, shaped, out, 'source')
    converted, version_ref = audit_fields(tools, collection['demo'], {'version':[9,35]}, shaped, out, 'converted')
    for row in shaped:
        ticks = range(row['first']-2, row['rejoin']+1)
        keys = [(tick,row['pawn'],row['serial']) for tick in ticks]
        if not all(converted.get(key,{}).get('version')==2 for key in keys):
            row['disposition'] = 'converted_version_or_lifetime_unverified'
            continue
        matches = []
        handoff = row.get('weapon_switch')
        for key in keys:
            state = source.get(key,{})
            matches.append(all(state.get(name) is not None for name in names)
                           and state['m_fFlags']&1 and state['m_hActiveWeapon']==held_at(row['weapon'], key[0], handoff)
                           and state['m_lifeState']==0 and state['m_iHealth']>0)
        row['disposition'] = 'source_confirmed' if all(matches) else 'source_ground_or_weapon_unverified'
        row['source_verified_ticks'] = sum(bool(ok) for ok in matches)
        if handoff and all(matches):
            labels = range(handoff['tick']-3, handoff['tick']+4)
            cycles = [source.get((tick,row['pawn'],row['serial']),{}).get('legacy_cycle') for tick in labels]
            if not all(tick in clean for tick in ticks) or not continuous_handoff_cycle(cycles):
                row['disposition'] = 'source_weapon_switch_cycle_unverified'
            else:
                handoff['source_cycle'] = cycles
    return dict(source=source_ref, converted=version_ref)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--windows',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--cadence-denominator', type=int, default=DEFAULT_CADENCE_DENOMINATOR,
                        help='The maximum correction rate as a reciprocal fraction of the recorded phase stride')
    parser.add_argument('--until-fade', action='store_true', help='Find a decoded, source-confirmed authored release')
    parser.add_argument('--allow-weapon-switch', action='store_true',
                        help='Allow one source-confirmed switch with continuous grounded locomotion')
    parser.add_argument('--slowdown-study',type=Path,
                        help='Hold recorded cadence through the matched source walk transition')
    parser.add_argument('--lookahead',type=int,choices=(LOOKAHEAD,FADE_LOOKAHEAD),
                        help='Use a bounded extent already present in the source projection')
    args = parser.parse_args(argv)
    if args.allow_weapon_switch and args.until_fade:
        parser.error('--allow-weapon-switch requires a relaxed rejoin')
    io.require(args.cadence_denominator >= 3, 'Cadence bound of one third or less required')
    fresh_directory(args.out)
    collection_ref, collection = document(args.windows)
    witness_ref, witness = document(collection['source_witness']['path'])
    io.require(collection['schema']=='grounded-phase-bank-windows.v1'
               and witness_ref==collection['source_witness']
               and witness['schema']=='locomotion-source-edge-witness.2000948.v1'
               and all(pin_demo(collection[key]['path'])==witness[key]==collection[key] for key in ('source','demo')),
               'Exact witnessed bank windows required')
    window_edges = sorted((window['edge'] for window in collection['windows']), key=lambda r:(r['pawn'],r['tick']))
    admitted = sorted((r for r in witness['rows'] if steady_source_edge(r)), key=lambda r:(r['pawn'],r['tick']))
    io.require(window_edges==admitted and collection['input_edges']==len(witness['rows']),
               'Complete source-witnessed collection required')
    projected_extent = collection.get('lookahead',LOOKAHEAD)
    lookahead = args.lookahead or (projected_extent if args.until_fade else LOOKAHEAD)
    io.require(projected_extent in (LOOKAHEAD,FADE_LOOKAHEAD) and lookahead <= projected_extent,
               'Requested lookahead must fit the sealed phase projection')
    mapping_ref, resources = io.document(DEFAULT_PROFILE)
    mapping, tools = ResourceIndexMap(resources), Toolset()
    schemareader = witness['schemareader']
    io.require(io.pin(schemareader['path'])==schemareader, 'Reviewed source schema reader required')
    windows = collection['windows']
    hold_through = None
    if args.slowdown_study:
        io.require(not args.until_fade,'Slowdown hold needs a relaxed rejoin')
        study, actor, before, hold_through = slowdown_hold(args.slowdown_study,collection['source'])
        matches = [w for w in windows if (w['edge']['pawn'],w['edge']['serial'])==actor and
                   0 < before-w['edge']['tick'] < lookahead and hold_through-w['edge']['tick'] < lookahead]
        only, = matches
        windows = [only]
    results = [observe(window, mapping, args.cadence_denominator, until_fade=args.until_fade,
                       lookahead=lookahead,hold_through=hold_through,
                       allow_weapon_switch=args.allow_weapon_switch) for window in windows]
    args.out.mkdir()
    queries = confirm_source(tools, schemareader, collection, results, args.out)
    tools.check_unchanged()
    io.require(all(pin_demo(collection[key]['path'])==collection[key] for key in ('source','demo'))
               and io.pin(DEFAULT_PROFILE)==mapping_ref and io.pin(args.windows)==collection_ref
               and io.pin(witness_ref['path'])==witness_ref and io.pin(schemareader['path'])==schemareader,
               'Phase-plan inputs changed')
    counts = Counter(row['disposition'] for row in results)
    counts['outside_steady_source_scope'] = collection['input_edges']-len(collection['windows'])
    report = dict(schema='grounded-phase-carry-plan.v1', producer=io.pin(__file__), collection=collection_ref,
                  source_witness=collection['source_witness'], source=collection['source'], demo=collection['demo'],
                  resource_mapping=mapping_ref, schemareader=schemareader, toolset=tools.receipt(), queries=queries,
                  cadence_denominator=args.cadence_denominator, counts=counts, rows=results, native_qualified=False)
    if args.until_fade:
        report.update(release_mode='fade', lookahead=lookahead)
    elif args.lookahead:
        report['lookahead'] = lookahead
    if args.slowdown_study:
        io.require(io.pin(args.slowdown_study)==study,'Slowdown study changed')
        report['slowdown_study'] = study
    path = args.out/'result.json'
    with path.open('x',encoding='utf8',newline='\n') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(path), counts=counts)),flush=True)


if __name__=='__main__':
    main()
