"""Prepare and measure a source-clock-admitted grounded carry in the independent match."""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

from ..build_phase_carry_window_v1 import ordered_repair_checkpoints
from ..collect_grounded_phase_windows_v1 import FADE_LOOKAHEAD
from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_toolset_v1 import Toolset
from ..demo_file_io_v1 import pin_demo
from ..dockcase_output_path_v1 import fresh_directory
from ..exact_seek_console_barrier_v1 import wait_exact_seek
from ..extract_legacy_action_intents_v1 import scalar, serializer_paths
from ..numeric_report_io_v1 import document
from ..plan_source_weapon_probes_v1 import class_and_packet_index
from .. import reapply_verified_weapon_switch_v1 as reapplication
from ..score_grounded_weapon_switch_v1 import native_rows, score
from ..stream_entity_audit_v1 import run
from .capture_readonly_pose_step_2000946_v4 import main as capture
from .normal_step_preroll_2000946_v2 import advance_followed
from .owned_demo_prediction_2000947_v1 import Control
from .readonly_observer_modes_2000948_v1 import validate_observer_modes
from .readonly_pose_2000948_v1 import OwnedReader
from .readonly_weapon_identity_2000948_v1 import weapon_identity


PAWN_FIELDS = ('m_iHealth', 'm_lifeState', 'm_hActiveWeapon', 'm_fFlags')
WEAPON_FIELDS = ('m_iItemDefinitionIndex', 'm_nSubclassID', 'm_hOwnerEntity')


def switch_edit(path):
    ref, edit = document(path)
    if edit['schema'] != 'verified-weapon-switch-reapplication.v1':
        return ref, edit, None
    applied = edit
    build_ref, build = document(applied['build']['path'])
    native_ref, native = document(applied['native']['path'])
    io.require(applied['producer'] == io.pin(reapplication.__file__) and
               build_ref == applied['build'] and native_ref == applied['native'] and
               build['schema'] == 'grounded-bank-phase-carry-window.v1' and
               build['original'] == applied['source'] and build['schedule'] == applied['schedule'] and
               native['edit'] == build_ref and native['passes_paired_screen'] is True and
               native['checks'].keys() == reapplication.GATES and all(v is True for v in native['checks'].values()) and
               applied['events_preserved'] == build['checks']['events_preserved'] and
               applied['frame_count'] == build['checks']['frame_count'] and
               all(pin_demo(x['path']) == x for x in (applied['input'], applied['output'])),
               'Verified reapplication with exact inputs, output and native gate required')
    return ref, dict(build, parent=applied['input'], candidate=applied['output']), applied


def state(demo, pawn, handle, weapon_class, labels, out, tools, schema, checkpoint_ticks=(), *, switch=None):
    classes, packets = class_and_packet_index(demo['path'])
    io.require(set(labels) <= set(packets), 'Probe labels missing from paired source/converted packets')
    held = {label: switch['weapon'] if switch and label >= switch['tick'] else handle for label in labels}
    roles = [('CCSPlayerPawn', pawn, PAWN_FIELDS, labels),
             (weapon_class, handle, WEAPON_FIELDS, [t for t in labels if held[t] == handle])]
    if switch:
        roles.append((switch['weapon_class'], switch['weapon'], WEAPON_FIELDS,
                      [t for t in labels if held[t] == switch['weapon']]))
    expected = {(t, wire) for t in labels for wire in (pawn, held[t])}
    queries, lookup = [], {}
    for name, wire, fields, ticks in roles:
        paths = serializer_paths(schema, demo['path'], name, fields)
        class_id = classes[name]
        lookup[class_id] = {tuple(path): field for field, path in paths.items()}
        queries.extend(dict(tick=t, entity_id=wire & 16383, class_id=class_id, serial=wire >> 14,
                            field_paths=list(paths.values())) for t in ticks)
    out.write_text(json.dumps(dict(queries=queries)), encoding='utf8')
    values, counts = defaultdict(dict), Counter()
    for row in run([str(tools.tool('audit-entity-fields')), demo['path'], str(out)], out.with_suffix('.log'), timeout=240):
        key = (row['tick'], row['entity_id'] | (row['serial'] << 14))
        field = lookup[row['class_id']][tuple(row['field_path'])]
        value = scalar(row['value'])
        io.require(key in expected and
                   (field not in values[key] or (row['tick'] in checkpoint_ticks and values[key][field] == value)),
                   'Exact living source/converted field required')
        values[key][field] = value
        counts[key, field] += 1
    io.require(set(values) == expected and
               all(values[t, pawn].keys() == set(PAWN_FIELDS) and values[t, held[t]].keys() == set(WEAPON_FIELDS)
                   for t in labels),
               'Missing held state in the observation window')
    io.require(all(n == (2 if tick in checkpoint_ticks else 1) for ((tick, _), _), n in counts.items()),
               'Expected matching held state in both the ordinary and checkpoint snapshots')
    return values


def prepare(args):
    fresh_directory(args.out)
    plan_ref, plan = document(args.prior)
    clock_ref, clock = document(args.clock)
    witness_ref, witness = document(clock['source_witness']['path'])
    io.require(plan['source'] == clock['source'] == witness['source'] and plan['candidate'] == clock['demo'] == witness['demo'] and
               clock['schema'] == 'legacy-cycle-edge-census.v1' and witness_ref == clock['source_witness'],
               'Exact original and converted cohort required')
    source, parent = plan['source'], plan['candidate']
    io.require(pin_demo(source['path']) == source and pin_demo(parent['path']) == parent and
               io.pin(witness['schemareader']['path']) == witness['schemareader'], 'Probe inputs changed')
    switch_ref, edit, applied = None, None, None
    if args.switch_edit:
        switch_ref, edit, applied = switch_edit(args.switch_edit)
        if applied:
            parent = edit['parent']
    pawn = args.pawn
    first, stop = args.first, args.stop
    start = first - 9 if args.observation_start is None else args.observation_start
    end = stop + 10 if args.observation_end is None else args.observation_end
    io.require(0 < start < first < stop < end and stop - first <= FADE_LOOKAHEAD and
               first-start <= 64 and end-stop <= 64,
               'Bounded held-state probe required')
    observation, = (r for r in clock['rows'] if (r['pawn'], r['tick']) == (pawn, first))
    io.require(observation['status'] == 'continuous_source_cycle', 'Source cycle does not support carrying phase')
    roster, = (r for r in plan['roster'] if r['pawn'] == pawn)
    pawn_wire, handle = roster['pawn_wire_handle'], observation['held_weapon']
    io.require(pawn_wire == (pawn | (observation['serial'] << 14)), 'Source pawn generation differs')
    signals_ref, signals = document(args.signals)
    checkpoints = sorted(t for t in signals['checkpoints'] if start <= t <= end)
    io.require(signals['source'] == source and
               ordered_repair_checkpoints(source['path'], start, end) == checkpoints and
               ordered_repair_checkpoints(parent['path'], start, end) == checkpoints,
               'Matched source signals and ordered seek snapshots required')
    weapon = signals['weapon_generations'][str(handle)]
    io.require((weapon['entity'] | (weapon['serial'] << 14)) == handle, 'Exact weapon generation differs')
    switch = None
    if edit:
        observed = edit['weapon_switch']
        io.require(edit['schema'] == 'grounded-bank-phase-carry-window.v1' and edit['parent'] == parent and
                   edit['original'] == source and edit['source_cycle']['proof'] == clock_ref and
                   (edit['pawn'], edit['serial'], edit['weapon'], edit['first'], edit['restored_publication']) ==
                   (pawn, observation['serial'], handle, first, stop) and
                   first < observed['tick'] <= end-2 and not checkpoints,
                   'Exact audited grounded switch and ordinary packets required')
        replacement = signals['weapon_generations'][str(observed['weapon'])]
        io.require((replacement['entity'] | (replacement['serial'] << 14)) == observed['weapon'] != handle,
                   'Exact replacement weapon generation differs')
        switch = dict(observed, weapon_class=replacement['class_name'])
    labels = range(start, end + 1)
    args.out.mkdir()
    tools = Toolset()
    a, b = (state(demo, pawn_wire, handle, weapon['class_name'], labels, args.out / f'{role}.json',
                  tools, witness['schemareader']['path'], checkpoints, switch=switch)
            for role, demo in (('source', source), ('parent', parent)))
    native_item = a[start, handle]
    switch_tick = switch['tick'] if switch else end+1
    items = {handle: native_item}
    if switch:
        items[switch['weapon']] = a[switch_tick, switch['weapon']]
    io.require(a == b and all(item['m_hOwnerEntity'] == pawn_wire for item in items.values()),
               'Paired held weapon values or owners differ')
    for t in labels:
        active = handle if t < switch_tick else switch['weapon']
        pawn_state = a[t, pawn_wire]
        io.require(pawn_state['m_hActiveWeapon'] == active and pawn_state['m_lifeState'] == 0 and
                   pawn_state['m_iHealth'] > 0 and a[t, active] == items[active],
                   'Paired held state differs from the expected weapon timeline')
    point = dict(pawn=pawn, tick=start, start=start, end=end, handle=handle, weapon_class=weapon['class_name'],
                 subclass=native_item['m_nSubclassID'], player=roster['player'], pawn_wire_handle=pawn_wire,
                 source_snapshot=a[start, pawn_wire], candidate_snapshot=b[start, pawn_wire],
                 expected_item=native_item['m_iItemDefinitionIndex'])
    points = sorted([*plan['points'], point], key=lambda p: (p['tick'], p['pawn']))
    groups = len({(p['weapon_class'], p['subclass']) for p in points})
    tools.check_unchanged()
    evidence = dict(schema='source-clock-carry-playback-plan.v1', producer=io.pin(__file__), clock=clock_ref,
                    prior=plan_ref, signals=signals_ref, point=point, pawn=pawn, first=first, stop=stop,
                    paired_held_state=True, held_labels=len(labels), compared_cells=sum(map(len, a.values())),
                    queries=[io.pin(args.out / f'{role}.json') for role in ('source', 'parent')], source=source, parent=parent)
    if switch:
        evidence['weapon_switch'] = dict(switch, edit=switch_ref, expected_identity=items[switch['weapon']])
    if checkpoints:
        evidence['ordered_checkpoints'] = checkpoints
        seek_labels = sorted({stop + 1} | {t + offset for t in checkpoints for offset in (-1, 0, 1, 2)})
        evidence['checkpoint_probes'] = [
            dict(point, tick=t, source_snapshot=a[t,pawn_wire], candidate_snapshot=b[t,pawn_wire])
            for t in seek_labels if t in labels
        ]
    for name, data in (('result.json', evidence), ('base-probe.json', dict(plan, candidate=parent, points=points, covered_groups=groups,
                                                             source_class_subclass_groups=groups))):
        path = args.out / name
        with path.open('x', encoding='utf8') as file:
            json.dump(data, file, indent=2, allow_nan=False)
            file.write('\n')


def observe(args):
    ref, plan = document(args.plan)
    base = args.plan.with_name('base-probe.json')
    base_ref, base_doc = document(base)
    io.require(plan['schema'] == 'source-clock-carry-playback-plan.v1' and plan['paired_held_state'] and
               plan['point'] in base_doc['points'] and base_doc['candidate'] == plan['parent'],
               'Exact paired independent probe required')
    deps = [args.plan, base]
    switch = plan.get('weapon_switch')
    checkpoints = plan.get('ordered_checkpoints', [])
    seek_points = plan.get('checkpoint_probes', []) if args.checkpoint_seeks else []
    io.require(not args.checkpoint_seeks or (args.edit and checkpoints and seek_points),
               'Checkpoint seek observation needs an audited edit and paired seek points')
    if args.edit:
        edit_ref, edit, applied = switch_edit(args.edit)
        io.require(edit['original'] == plan['source'] and edit['parent'] == plan['parent'] and
                   edit['source_cycle']['proof'] == plan['clock'] and
                   (edit['pawn'], edit['first'], edit['restored_publication']) == (plan['pawn'], plan['first'], plan['stop']) and
                   edit['checks']['all_target_bytes_slots_topologies_resident_verified'] and
                   edit['checks']['untouched_frames_byte_exact'] and edit['checks']['non_entity_messages_equal'] and
                   edit['checks']['events_preserved'] == 19885, 'Exact audited paired candidate required')
        if switch:
            io.require(switch['edit'] == edit_ref and
                       all(switch[k] == edit['weapon_switch'][k] for k in ('tick', 'weapon', 'source_cycle')),
                       'Weapon-switch probe differs from the audited candidate')
        else:
            io.require('weapon_switch' not in edit, 'Weapon-switch candidate requires its exact paired plan')
        base = args.edited_probe or args.plan.with_name(
            'checkpoint-seek-probe.json' if seek_points else 'edited-probe.json')
        io.ordinary_path(base.parent, (io.SCRATCH,))
        rebound = dict(base_doc, candidate=edit['candidate'], carry=edit_ref,
                       source_probe=base_ref, paired_plan=ref)
        if seek_points:
            io.require(edit.get('checkpoints') == checkpoints, 'Probe and edited snapshot labels differ')
            rebound['points'] = sorted([*base_doc['points'], *seek_points], key=lambda p: (p['tick'], p['pawn']))
        if base.exists():
            io.require(document(base)[1] == rebound, 'Existing paired probe differs')
        else:
            with base.open('x', encoding='utf8') as file:
                json.dump(rebound, file, indent=2, allow_nan=False)
        deps.extend([args.edit, base])
        if applied:
            deps.extend(Path(applied[key]['path']) for key in ('build', 'native'))
    scripts = Path(__file__).parent
    deps += [scripts / name for name in ('normal_step_preroll_2000946_v2.py', 'readonly_pose_2000947_v1.py',
             'readonly_scene_owner_2000948_v1.py', 'owned_demo_prediction_2000947_v1.py',
             'observer_preroll_2000943_v1.py', 'follow_observer_target_v1.py', 'weapon_probe_schedule_2000943_v1.py')]
    deps += [scripts.parent / name for name in ('readonly_pose_metrics_v1.py', 'exact_seek_console_barrier_v1.py',
             'profiles/weapon_identity_2000948.json', 'profiles/observer_modes_2000948.json')]
    options = ['--source-weapon-plan', str(base), '--opening-tick', '0', '--fast', '--exact-seek',
               '--seek-timescale', '.01', '--weapon-identity', '--paired-owner-inventory',
               '--observer-modes', '3', '--fps-limit', '30', '--observer-preroll-ticks', '2', '--out', str(args.out)]
    readers = {'identity': weapon_identity}
    prepare_running_actor = None
    if switch:
        def prepare_running_actor(reader, index, handle):
            return reader.prime_held_switch(index, handle, switch['weapon'])
    if seek_points:
        from .capture_stock_recipe_version_ab_2000948_v1 import current_wire
        options += ['--task-wire-state', '--task-wire-data', '--probe-ticks', *(str(p['tick']) for p in seek_points)]
        readers['wire'] = current_wire
        deps += [scripts / name for name in ('capture_stock_recipe_version_ab_2000948_v1.py',
                                            'readonly_task_wire_state_2000943_v1.py')]
    else:
        span = plan['point']['end'] - plan['point']['start']
        seconds = max(3.6, math.ceil((span + 16) * 10 / 32) / 10)
        options += ['--probe-ticks', str(plan['point']['tick']), '--label-boundaries', '--gait-joints',
                    '--run-timescale', '.125', '--fixed-frame-time', '.0078125', '--fixed-frame-time-during-run',
                    '--run-sample-limit', '1500', '--run-seconds', str(seconds)]
    return capture(
        options, reader_class=OwnedReader,
        observer_validator=validate_observer_modes, capture_family='2000948', adapter_source=Path(__file__),
        adapter_dependencies=deps, task_readers=readers, console_control=Control(1),
        exact_seek_waiter=wait_exact_seek, preroll_runner=advance_followed,
        prepare_running_actor=prepare_running_actor)


def score_applied(args):
    edit_ref, edit, applied = switch_edit(args.edit)
    plan_ref, plan = document(args.plan)
    probe_ref, _ = document(args.plan.with_name('base-probe.json'))
    io.require(applied and plan['weapon_switch']['edit'] == edit_ref and edit['parent'] == plan['parent'],
               'Observation plan must bind the exact reapplication')
    before_ref, before, before_omissions = native_rows(args.base, edit['parent'], plan, plan_ref, probe_ref)
    after_ref, after, after_omissions = native_rows(args.variant, edit['candidate'], plan, plan_ref, probe_ref,
                                                    edit_ref=edit_ref)
    roots = []
    for tick in sorted(before.keys() & after.keys()):
        parent_root, candidate_root = before[tick]['pawn_root'], after[tick]['pawn_root']
        if parent_root != candidate_root:
            roots.append(dict(tick=tick, parent_root=parent_root, candidate_root=candidate_root,
                              distance=math.dist(parent_root, candidate_root),
                              matching_parent_neighbors=[n for n in (tick-1, tick+1)
                                                         if n in before and before[n]['pawn_root'] == candidate_root],
                              candidate_scene_origin=after[tick].get('pawn_scene_origin')))
    result = dict(schema='reapplied-grounded-weapon-switch-native-comparison.v1', producer=io.pin(__file__),
                  scoring=io.pin(score.__code__.co_filename), plan=plan_ref, reapplication=edit_ref,
                  parent=before_ref, candidate=after_ref, output=edit['candidate'],
                  parent_omissions=before_omissions, candidate_omissions=after_omissions,
                  world_root_mismatches=roots, promoted=False, **score(plan, before, after))
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), labels=result['labels'], checks=result['checks'])))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    jobs = parser.add_subparsers(dest='job', required=True)
    check = jobs.add_parser('prepare')
    for name in ('prior', 'clock', 'signals', 'out'):
        check.add_argument('--' + name, type=Path, required=True)
    for name in ('pawn', 'first', 'stop'):
        check.add_argument('--' + name, type=int, required=True)
    check.add_argument('--observation-start', type=int, help='Paused label before the phase window')
    check.add_argument('--observation-end', type=int, help='Last compared label after phase restoration')
    check.add_argument('--switch-edit', type=Path, help='Audited grounded carry or checked public reapplication')
    play = jobs.add_parser('observe')
    for name in ('plan', 'out'):
        play.add_argument('--' + name, type=Path, required=True)
    play.add_argument('--edit', type=Path)
    play.add_argument('--edited-probe', type=Path, help='Write a separate observer plan for another audited edit')
    play.add_argument('--checkpoint-seeks', action='store_true', help='Read task bytes at the source-verified seek labels')
    verify = jobs.add_parser('score-applied', help='Compare the exact input and output of a verified reapplication')
    for name in ('plan', 'edit', 'base', 'variant', 'out'):
        verify.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    if args.job == 'observe':
        io.require(not args.edited_probe or args.edit, 'A separate observer plan requires an audited edit')
    if args.job == 'score-applied':
        return score_applied(args)
    return prepare(args) if args.job == 'prepare' else observe(args)


if __name__ == '__main__':
    raise SystemExit(main())
