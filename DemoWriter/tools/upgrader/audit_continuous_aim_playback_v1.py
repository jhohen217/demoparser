"""Audit full r22 traversal and native recipe reads at Aim span boundaries."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from .audit_continuous_aim_cache_native_v1 import cache_entry, task_fields
from .audit_external_player_state_v1 import class_id
from .audit_r22_aim_subtype_native_v1 import compare_pose, observations
from .animtask_context_codec_2000943_v1 import decode
from .build_continuous_aim_candidate_v1 import HIGH1, LENGTH, SLOT, VERSION, ask
from .current_capture_2000939.validate_native_playback_2000947_v1 import exact_seeks_passed, passed
from .current_capture_2000939.audit_continuous_557_resource_log_comparison_v1 import failures
from .current_capture_2000939.capture_readonly_aim_through_checkpoint_2000947_v1 import COLD, STEPPED, STEPS
from .current_capture_2000939.capture_readonly_aim_from_checkpoint_2000947_v1 import ENDPOINT, FROM_CHECKPOINT_STEPS
from .demo_file_io_v1 import pin_demo
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document
from .project_continuous_body_aim_v1 import io, pinned_document
from .source_state_deltas_v1 import expand, verify


SEEKS = (1, 833, 835, 1281, 1285, 2893, 2947, 3039, 3045, 3100, 3170, 3188, 3230,
         3840, 3841, 3842, 5529, 5585, 6051, 6200)


def capture_actors(native, demo, labels, actor):
    """Admit a drifting pause only for its separately paired wire reads."""
    all_samples = native['samples']
    io.require([sample['actual_paused_console_label'] for sample in all_samples] == list(labels),
               'All declared pause labels required')
    stable = [sample for sample in all_samples if sample['raw_tick_candidate_stable']]
    actors = observations(dict(native, samples=stable), demo,
                          [sample['actual_paused_console_label'] for sample in stable], actor)
    for sample in all_samples:
        label = sample['actual_paused_console_label']
        if label in actors:
            continue
        selected, = sample['actors']
        io.require(not sample['errors'] and sample['console_label_stable']
                   and selected['index'] == actor['pawn'] and selected['source_wire_handle'] == actor['pawn_wire']
                   and selected['two_pass_equal'], 'Paired actor observation during drifting pause required')
        pair = selected['task_wire_state']
        io.require(pair['two_pass_equal'] and
                   all(pair['before_clock'][key] == pair['after_clock'][key] for key in ('tick_candidate', 'time_candidate')),
                   'A drifting sample is usable only for independently stable reads')
        actors[label] = selected
    return actors


def read_native_recipes(reader, demo, query, wire_id, ticks):
    cid = class_id(Path(demo['path']).read_bytes(), 'CCSPlayerPawn')
    keys = [(wire_id, t) for t in ticks]
    heads = ask(reader, demo['path'], query, cid, {key: [VERSION, LENGTH, SLOT] for key in keys})
    chosen = {}
    paths = {}
    for (key, _), fields in heads.items():
        version = int(fields[VERSION][4:-1])
        slot, length = (int(fields[f][4:-1]) for f in (SLOT, LENGTH))
        io.require(version in (2, HIGH1) and 0 <= slot < 256 and 1 <= length <= 512,
                   'Supported live recipe header required')
        header = (version, slot, length)
        io.require(chosen.setdefault(key, header) == header, 'Physical recipe headers differ')
        paths[key] = [(9, 32, slot, 0)] + [(9, 33, i) for i in range(length)]
    readbacks = ask(reader, demo['path'], query, cid, paths)
    results = defaultdict(dict)
    for (key, meta), fields in readbacks.items():
        version, slot, length = chosen[key]
        payload = bytes(int(fields[9, 33, i][4:-1]) for i in range(length))
        topology = bytes(json.loads(fields[9, 32, slot, 0][7:-1]))
        results[key[1]][meta] = (version, slot, payload, topology)
    for tick, frames in results.items():
        io.require(len(set(frames.values())) == 1 and len(frames) == (2 if tick == 3841 else 1),
                   'Exact physical recipe and checkpoint copy count required')
    return {tick: next(iter(frames.values())) for tick, frames in results.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('construction', 'traversal', 'exact', 'cold', 'stepped', 'out'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--cold-repeat', type=Path)
    parser.add_argument('--checkpoint-entry', type=Path)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    construction_ref, construction = document(args.construction)
    io.require(construction['schema'] == 'continuous-r22-aim-candidate.2000947.v1'
               and construction['checkpoint_label'] == 3841, 'Exact audited r22 candidate required')
    demo = construction['candidate']
    io.require(pin_demo(demo['path']) == demo, 'Candidate changed')
    emission = pinned_document(construction['emission_plan'])
    role = pinned_document(emission['role_audit'])
    original = pinned_document(role['original'])
    reader = original['packet_reader']
    io.require(io.pin(reader['path']) == reader, 'Exact physical packet reader required')
    source_actor, = [a for a in original['actors'] if a['actor']['pawn'] == 143]
    actor = source_actor['actor']
    catalog = pinned_document(source_actor['catalog'])
    clocks = [(row['label'], row['server_tick']) for row in original['clock']]
    verify(catalog['records'], clocks, catalog['source_digest'], len(clocks))
    recorded = {t: (header, row['m_hActiveWeapon']) for t, header, row in expand(catalog['records'], clocks) if t in COLD}
    query = args.out.with_suffix('.temporary-query.json')
    io.require(not query.exists(), 'Fresh readback query required')
    expected = read_native_recipes(reader, demo, query, actor['pawn_wire'], COLD)
    traversal_ref, traversal = document(args.traversal)
    exact_ref, exact = document(args.exact)
    io.require(traversal['source_sha256'] == exact['source_sha256'] == demo['sha256']
               and traversal['runtime_sha256'] == exact['runtime_sha256'],
               'Traversal and seek receipts must be from these exact bytes and runtime')
    traversal_ok = passed(traversal, SEEKS) and traversal.get('natural_timescale') == 1
    exact_ok = exact_seeks_passed(exact, SEEKS)
    rows, samples, references = {}, {}, {}
    adapter_sources = None
    roles = [('cold', 0, COLD, args.cold), ('stepped', STEPS, STEPPED, args.stepped)]
    if args.cold_repeat:
        roles.append(('cold_repeat', 0, COLD, args.cold_repeat))
    if args.checkpoint_entry:
        roles.append(('checkpoint_entry', FROM_CHECKPOINT_STEPS, (ENDPOINT,), args.checkpoint_entry))
    for name, steps, labels, path in roles:
        ref, native = native_document(path)
        io.require(native['runtime']['sha256'] == exact['runtime_sha256'] and native['observer_preroll_ticks'] == steps,
                   'Matched installed runtime and declared observer phase required')
        if adapter_sources is None:
            adapter_sources = native['adapter_sources']
        if name == 'checkpoint_entry':
            io.require(all(ref in native['adapter_sources'] for ref in [*adapter_sources, references['stepped']]),
                       'Checkpoint entry must retain the same reader and bind its stepped control')
        else:
            io.require(native['adapter_sources'] == adapter_sources, 'Native reader sources differ across phases')
        actors = capture_actors(native, demo, labels, actor)
        rows[name] = {}
        samples[name] = actors
        references[name] = ref
        for label, sample in zip(labels, native['samples'], strict=True):
            version, slot, payload, topology = expected[label]
            actual = actors[label]
            clock = actual['raw_clock']
            context = construction['candidates_context']['high1' if version == HIGH1 else 'low2']
            task_fields(actual, payload.hex(), context)
            aim = {field['name'].split('.aim.', 1)[1]: field['raw']
                   for field in decode(topology, payload, context)['payload']['fields'] if '.aim.' in field['name']}
            cache_dependent = version == HIGH1 and 0 < aim['member80.raw8'] < 255 and not aim['member94.raw1']
            if label == STEPPED[-1]:
                io.require(cache_dependent, 'Last comparison must select a cache-dependent recipe after checkpoint')
            header, held = recorded[label]
            io.require(int.from_bytes(payload[:4], 'little') == header and held == actual['active_weapon_wire_handle'],
                       'Original physical packet clock and held handle must match')
            witness = sample.get('observer_preroll_witness')
            if steps:
                blocks = witness['blocks']
                start = label-steps
                checkpoint = construction['checkpoint_label']
                io.require((start == checkpoint if name == 'checkpoint_entry' else start < checkpoint)
                           and witness['start_label'] == start
                           and witness['target_label'] == label and witness['step_ticks'] == steps
                           and witness['ending_pause_verified'] and not witness['fast_seek_issued']
                           and [b['start_label'] for b in blocks] == list(range(start, label, 8))
                           and all(b['target_label'] == min(b['start_label']+8, label)
                                   and b['step_ticks'] == b['target_label']-b['start_label']
                                   and b['ending_pause_verified'] and b['paused_start_barrier']['stable']
                                   and not b['fast_seek_issued'] for b in blocks),
                           'Stepped control must retain its declared checkpoint history')
            else:
                io.require(witness is None, 'Cold arm must use direct seeks')
            graph = actual['animation']['pawn']
            item = actual['native_weapon_identity']
            io.require(item['two_pass_equal'] and item['weapon_full_handle'] == actual['active_weapon_full_handle'],
                       'Stable typed held item required')
            rows[name][label] = dict(version=version, recorded_slot=slot, header=header, native_tick=clock['tick_candidate'],
                                     native_time=clock['time_candidate'], held_handle=held,
                                     surrounding_pause_clock_stable=sample['raw_tick_candidate_stable'],
                                     surrounding_pause_start=sample['before_clock']['tick_candidate'],
                                     surrounding_pause_end=sample['after_clock']['tick_candidate'],
                                     graph_epoch=graph['m_nServerGraphInstanceIteration'],
                                     context_epoch=graph['m_nServerSerializationContextIteration'],
                                     weapon_model=actual['weapon']['model_name'],
                                     item=item['values'], declared_cache_dependent=cache_dependent,
                                     hand_weight=aim['member80.raw8'],
                                     cache=cache_entry(actual, construction['cache_id']))
    comparisons = {}
    for name, _, _, _ in roles:
        if name == 'stepped':
            continue
        comparisons[name] = {}
        for label in (t for t in STEPPED if t in rows[name]):
            a, b = rows[name][label], rows['stepped'][label]
            io.require(a['item'] == b['item'] and a['weapon_model'] == b['weapon_model'],
                       'Held item differs across phases')
            same_clock = all(a[k] == b[k] for k in ('native_tick', 'native_time'))
            stable = a['surrounding_pause_clock_stable'] and b['surrounding_pause_clock_stable']
            compared = dict(matched_clock=same_clock, both_pause_clocks_stable=stable,
                            matched_graph_epoch=a['graph_epoch'] == b['graph_epoch'],
                            matched_context_epoch=a['context_epoch'] == b['context_epoch'],
                            equal_cache_locals=bool(a['cache'].get('local_sha256')) and
                            a['cache']['local_sha256'] == b['cache'].get('local_sha256'))
            if same_clock and stable:
                for part in ('pawn', 'weapon'):
                    compared[part] = compare_pose(samples[name][label][part], samples['stepped'][label][part])
            comparisons[name][label] = compared
    log = args.traversal.parent/'netcon.private.log'
    warnings = sorted(failures(log.read_text(encoding='utf8', errors='replace')))
    refs = [construction_ref, traversal_ref, exact_ref, *references.values(), reader]
    io.require(all(io.pin(ref['path']) == ref for ref in refs) and pin_demo(demo['path']) == demo,
               'Native playback evidence changed')
    result = dict(schema='native-r22-continuous-aim-playback.2000947.v1', producer=io.pin(__file__),
                  construction=construction_ref, candidate=demo, traversal=traversal_ref, exact=exact_ref,
                  readbacks=references, actor=actor, natural_end_observed=traversal.get('natural_end_observed'),
                  traversal_and_resume_passed=traversal_ok, exact_seeks_passed=exact_ok,
                  native_exact_task_vector_reads=sum(len(x) for x in rows.values()),
                  requested_exact_and_resumed_seek_labels=SEEKS,
                  rows=rows, comparisons=comparisons, warning_paths=warnings, warning_log=io.pin(log),
                  temporary_query=io.pin(query), frames_saved=0, whole_demo_pose_accuracy_qualified=False,
                  conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), comparisons={
        role: {t: r['matched_clock'] for t, r in checks.items()} for role, checks in comparisons.items()},
                          traversal_and_resume_passed=traversal_ok, exact_seeks_passed=exact_ok,
                          warnings=len(warnings))))
    return 0 if traversal_ok and exact_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
