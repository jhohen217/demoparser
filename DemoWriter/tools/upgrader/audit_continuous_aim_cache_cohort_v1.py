"""Compare source Aim cache probes at matched native clocks and weapon identities."""
import argparse
import json
from pathlib import Path

from .animtask_context_codec_2000943_v1 import decode
from .audit_continuous_aim_cache_native_v1 import cache_entry, task_fields
from .audit_r22_aim_subtype_native_v1 import attachment, compare_pose, observations
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import wire
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document


def sample_row(case, cohort, role, sample, actor):
    label = sample['actual_paused_console_label']
    expected = case['witnesses'][str(label)]
    context = cohort['candidate_contexts']['low2' if role == 'baseline' else 'high1']
    payload = task_fields(actor, expected[role], context)
    bits = decode(bytes.fromhex(expected['topology']), payload, context)['payload']['fields']
    fields = {entry['name'].split('.aim.', 1)[1]: entry['raw'] for entry in bits if '.aim.' in entry['name']}
    io.require(bits[0]['raw'] == expected['header'] and
               actor['active_weapon_wire_handle'] == expected['source_handle'],
               'Native task clock or held weapon differs from original demo')
    item = actor['native_weapon_identity']
    io.require(item['two_pass_equal'] and item['weapon_full_handle'] == actor['active_weapon_full_handle'],
               'Stable typed held item required')
    if label >= case['first_read']:
        io.require(item['values']['m_iItemDefinitionIndex'] == case['item_definition'],
                   'Held item definition differs from declared transition')
    if role != 'baseline':
        expected_id = cohort['alternate_id'] if role == 'alternate' else cohort['seeded_id']
        io.require(fields['member70.raw6'] == expected_id and
                   all(fields[key] == value for key, value in expected['fields'].items()),
                   'Native Aim fields differ from the source projection')
    step = sample['observer_preroll_witness']
    io.require(step['ending_pause_verified'] and step['target_label'] == label and step['step_ticks'] == 8
               and step['start_label'] == label-8 and step['start_label'] < case['first']
               and step['paused_start_barrier']['stable'] and not step['fast_seek_issued'],
               'Warm arm must begin before the first cache publication and step to the exact label')
    graph = actor['animation']['pawn']
    raw = actor['raw_clock']
    return dict(clock=[raw['tick_candidate'], raw['time_candidate']], header=expected['header'],
                graph_epoch=graph['m_nServerGraphInstanceIteration'],
                context_epoch=graph['m_nServerSerializationContextIteration'],
                held_handle=expected['source_handle'], weapon_model=actor['weapon']['model_name'],
                item=item['values'], fields=fields, attachment=attachment(actor),
                seed=cache_entry(actor, cohort['seeded_id']), alternate=cache_entry(actor, cohort['alternate_id']))


def compare_endpoint(left, right, a, b):
    io.require(all(left[key] == right[key] for key in ('header', 'held_handle', 'weapon_model', 'item')),
               'Endpoint item evidence differs across roles')
    same_clock = left['clock'] == right['clock']
    return dict(matched_native_clock=same_clock,
                matched_graph_epoch=left['graph_epoch'] == right['graph_epoch'],
                matched_context_epoch=left['context_epoch'] == right['context_epoch'],
                pawn=compare_pose(a['pawn'], b['pawn']) if same_clock else None,
                weapon=compare_pose(a['weapon'], b['weapon']) if same_clock else None)


def compare_variant_packets(demos, cases):
    seeded, alternate = [list(wire.frames(Path(demos[role]['path']).read_bytes()))
                         for role in ('seeded', 'alternate')]
    changed = []
    for index, (a, b) in enumerate(zip(seeded, alternate, strict=True)):
        io.require(a[1:3] == b[1:3], 'Alternate packet command or label changed')
        if a[4] != b[4]:
            changed.append(dict(frame=index, command=a[1] & ~64, label=a[2]))
    io.require(len(changed) == len(cases) and
               {row['label'] for row in changed if row['command'] == 7} == {case['endpoint'] for case in cases},
               'Alternating the slot may only change the declared delta packets')
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('cohort', 'captures', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args(argv)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase result required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    cohort_ref, cohort = document(args.cohort)
    io.require(cohort['schema'] == 'continuous-r22-aim-cache-cohort.2000947.v1', 'Exact cohort schema required')
    baseline = cohort['baseline']
    demos = {'baseline': baseline, **{role: entry['candidate'] for role, entry in cohort['variants'].items()}}
    io.require(all(pin_demo(ref['path']) == ref for ref in demos.values()), 'Role demo changed')
    changed = compare_variant_packets(demos, cohort['cases'])
    results = []
    reference_runtime = reference_adapters = None
    for case in cohort['cases']:
        pawn = case['actor']['pawn']
        endpoint = case['endpoint']
        rows = {}
        actor_rows = {}
        native_refs = {}
        for role, demo in demos.items():
            ref, native = native_document(args.captures/f'{pawn}-{role}'/'result.json')
            labels = [case['first'], endpoint-1, endpoint] if role == 'seeded' else [endpoint]
            actors = observations(native, demo, labels, case['actor'])
            if reference_runtime is None:
                reference_runtime = native['runtime']
                reference_adapters = native['adapter_sources']
            io.require(native['runtime'] == reference_runtime and native['adapter_sources'] == reference_adapters,
                       'Native runtime or adapter differs across roles')
            rows[role] = {t: sample_row(case, cohort, role, sample, actors[t])
                          for t, sample in zip(labels, native['samples'], strict=True)}
            actor_rows[role] = actors
            native_refs[role] = ref
        prior = rows['seeded'][endpoint-1]['seed']
        reused = rows['seeded'][endpoint]['seed']
        switched = rows['alternate'][endpoint]
        baseline_delta = compare_endpoint(rows['baseline'][endpoint], rows['seeded'][endpoint],
                                          actor_rows['baseline'][endpoint], actor_rows['seeded'][endpoint])
        slot_delta = compare_endpoint(rows['seeded'][endpoint], switched,
                                      actor_rows['seeded'][endpoint], actor_rows['alternate'][endpoint])
        results.append(dict(pawn=pawn, weapon=case['weapon'], first_read=case['first_read'], endpoint=endpoint,
                            native=native_refs, rows=rows, low2_vs_seeded=baseline_delta, seeded_vs_alternate=slot_delta,
                            animated_seed_at_entry=rows['seeded'][case['first']]['seed']['non_reference'],
                            animated_seed_before_endpoint=prior['non_reference'],
                            animated_seed_after_endpoint=reused['non_reference'],
                            alternate_retains_prior_seed=bool(prior.get('local_sha256')) and
                            prior['local_sha256'] == switched['seed'].get('local_sha256'),
                            alternate_slot_animated=switched['alternate']['non_reference'],
                            alternate_slot_matches_seeded_endpoint=bool(reused.get('local_sha256')) and
                            reused['local_sha256'] == switched['alternate'].get('local_sha256')))
    io.require(io.pin(args.cohort) == cohort_ref
               and all(io.pin(ref['path']) == ref for r in results for ref in r['native'].values())
               and all(pin_demo(ref['path']) == ref for ref in demos.values()), 'Evidence changed during comparison')
    report = dict(schema='native-continuous-aim-cache-cohort.2000947.v1', producer=io.pin(__file__),
                  cohort=cohort_ref, runtime=reference_runtime, adapter_sources=reference_adapters, cases=results,
                  alternate_packet_differences=changed,
                  exact_task_reads=sum(len(samples) for r in results for samples in r['rows'].values()),
                  within_frame_consumption_qualified=False, arbitrary_seeks_qualified=False,
                  conversion_qualified=False, frames_saved=0, promoted=False)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), exact_reads=report['exact_task_reads'],
                          cohort=[dict(pawn=r['pawn'], clock_match=r['seeded_vs_alternate']['matched_native_clock'],
                                       alternate_retains_seed=r['alternate_retains_prior_seed'],
                                       alternate_animated=r['alternate_slot_animated']) for r in results])))


if __name__ == '__main__':
    main()
