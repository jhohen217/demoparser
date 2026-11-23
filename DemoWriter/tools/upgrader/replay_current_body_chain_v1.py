"""Rebuild a native-tested current body candidate with audited weapon timing."""

import argparse
import json
from pathlib import Path

from . import publish_current_body_timeline_v1 as publish
from . import repair_legacy_agent_creates_v1 as agents
from . import validate_light_probe_binding_v1 as light_probes
from .apply_bounded_timing_timeline_v1 import retire
from .check_native_playback_receipt_v1 import checked_playback
from .close_current_body_assets_v1 import close_assets, installed_rows
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo, read_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, legacy_build, read_header, recorded_map
from .numeric_report_io_v1 import document


SCHEMA = 'verified-current-body-chain.v1'
AGENT_WRITER = 'BB46F6D1DFC77CB66646DF12888F2AEA405343885E68A6E8792888566644F659'
BODY_WRITER = '4C63D21B6C7C785BDA28736C864CE1029130C1C5F0898A3493959244A939B71C'
TIMING_AUDITOR = '4A7153A7E555A4D90A04FB102260D1E9245CBB65ECDDA572FF0F28EB6C2663F6'
TIMING_SCHEMA_READER = '491EA220D004EE3143D7B46677A659D3FD798C462E8BE87D60A70205076E2C30'


def read_retained(reference):
    ref, data = document(reference['path'])
    io.require(ref == reference, 'Current body chain evidence changed')
    return data


def same_demo(actual, expected):
    return dict(actual, path=expected['path']) == expected


def checked_writer(ref, digest):
    path = Path(ref['path'])
    io.require(path.name == 'schedule-entity-fields-indexed.exe' and ref['sha256'] == digest and
               io.pin(path) == ref, 'Reviewed indexed writer required')
    return str(path)


def checked_inputs(source, plan):
    io.require(plan['schema'] == SCHEMA, 'Verified current body chain required')
    timing = read_retained(plan['timing'])
    receiver = timing['output']
    timeline = read_retained(plan['timeline'])
    model = read_retained(plan['agent_repair'])
    closure = read_retained(plan['asset_closure'])
    publication = read_retained(plan['publication'])
    readback = read_retained(plan['readback'])
    events = timeline['source_events_exact']
    io.require(timing['schema'] == 'source-built-timing-timeline-pilot.v1' and
               timing['source'] == timeline['source'] == source and
               timing['original_events_unchanged'] is True and timing['original_event_count'] == events and
               timing['resident_written_fields_verified'] > 0, 'Checked same-source weapon timing required')
    io.require(model['schema'] == 'legacy-agent-create-repair.v1' and
               closure['schema'] == 'r22-asset-closed-receiver.v1' and
               publication['schema'] == 'published-current-body-timeline.v1' and
               model['source'] == receiver and model['source_events'] == closure['events_exact'] == events and
               model['output'] == closure['parent'] == timeline['receiver'] and
               closure['output'] == publication['source'] and publication['timeline'] == plan['timeline'] and
               publication['events_exact'] == events and closure['worldmodel_table_identical'] is True,
               'Agent, asset and body receipts must describe the same receiver chain')
    io.require(readback['schema'] == 'published-r22-recipe-readback.v1' and
               readback['publication'] == plan['publication'] and
               readback['candidate'] == publication['candidate'] and readback['frames_saved'] == 0 and
               readback['full_recipes_verified'] == publication['recipe_publications'],
               'Complete body recipe readback required')
    return timing, model, closure, publication, timeline, events


def regenerate_trace(source, archived, out):
    from . import build_legacy_timing_trace_v1 as trace_builder
    from . import extract_legacy_action_intents_v1 as intents_builder
    from . import extract_legacy_timing_signals_v1 as signals_builder

    prior = read_retained(archived['trace'])
    io.require(prior['schema'] == 'legacy-built-timing-trace.v1' and prior['source'] == source and
               not prior.get('legacy_ssg08_bindings'), 'Current-body replay needs its checked source timing configuration')
    bank = prior['resource_bank']
    environment = bank['environment']
    exporter = environment['exporter']
    library = Path(environment['libraries'][0]['path']).parent
    io.require(io.pin(exporter['path']) == exporter and io.pin(environment['vpk']['path']) == environment['vpk'] and
               all(io.opened(ref['path'], roots=(library,))[0] == ref for ref in environment['libraries']),
               'Checked timing animation assets changed')
    auditor = archived['resident_auditor']
    aud_args = ['--resident-auditor', auditor['path'], '--resident-auditor-sha256', TIMING_AUDITOR]
    reader = archived['schema_reader']
    io.require(reader['sha256'] == TIMING_SCHEMA_READER and io.pin(reader['path']) == reader,
               'Reviewed timing serializer reader required')
    intents_dir, signals_dir, trace_dir = (out/name for name in ('source-intents', 'source-signals', 'source-timing'))
    try:
        intents_builder.main(['--source', source['path'], '--out', str(intents_dir), *aud_args,
                              '--schema-reader', reader['path'], '--schema-reader-sha256', TIMING_SCHEMA_READER])
    finally:
        for query in intents_dir.glob('*-query.jsonl'):
            retire(query, intents_dir)
    signals_builder.main(['--intents', str(intents_dir/'intents.json'), '--out', str(signals_dir), *aud_args])
    args = ['--signals', str(signals_dir/'signals.json'), '--out', str(trace_dir),
            '--resource-bank', str(Path(bank['manifest']['path']).parents[1]),
            '--exporter', exporter['path'], '--vrf-library', str(library)]
    for name in ('economy_opening_evidence', 'armored_knife_contact_evidence', 'primary_knife_attack_evidence'):
        refs = prior.get(name)
        if refs:
            refs = [refs] if isinstance(refs, dict) else refs
            io.require(all(io.pin(ref['path']) == ref for ref in refs), 'Timing calibration evidence changed')
            args.extend(['--'+name.replace('_', '-'), *(ref['path'] for ref in refs)])
    trace_builder.main(args)
    trace_ref, trace = document(trace_dir/'trace.json')
    io.require(trace['resource_bank']['environment'] == environment and trace['source'] == source and
               trace['counts'] == prior['counts'] and trace['gap_reasons'] == prior['gap_reasons'],
               'Fresh timing trace changed source, assets or coverage')
    return trace_ref


def regenerate_timing(source, archived, out):
    from . import build_legacy_timing_timeline_pilot_v1 as build_timing
    from . import source_timing_base_v1 as build_base

    base_dir, timing_dir = out/'schema-base', out/'weapon-timing'
    base = read_retained(archived['external_base_receipt'])
    target = base['target_reference']
    io.require(base['schema'] == build_base.SCHEMA and base['source'] == source and
               base['output'] == archived['base'] and pin_demo(target['path']) == target,
               'Checked source timing base and exact target schema reference required')
    writer = checked_writer(archived['writer'], AGENT_WRITER)
    auditor = archived['resident_auditor']
    io.require(auditor['sha256'] == TIMING_AUDITOR and io.pin(auditor['path']) == auditor and
               io.pin(archived['trace']['path']) == archived['trace'],
               'Reviewed resident auditor and timing trace required')
    build_base.main([source['path'], '--target-reference', target['path'], '--out', str(base_dir)])
    base_ref, rebuilt_base = document(base_dir/'receipt.json')
    io.require(same_demo(rebuilt_base['output'], archived['base']) and
               rebuilt_base['source'] == source and rebuilt_base['target_reference'] == target,
               'Rebuilt schema base differs from the checked timing receiver')
    trace_ref = regenerate_trace(source, archived, out)
    build_timing.main(['--trace', trace_ref['path'], '--writer', writer,
                       '--writer-sha256', AGENT_WRITER, '--resident-auditor', auditor['path'],
                       '--resident-auditor-sha256', TIMING_AUDITOR, '--bounded-schedule',
                       '--external-base-receipt', base_ref['path'], '--out', str(timing_dir)])
    timing_ref, timing = document(timing_dir/'pilot.json')
    io.require(same_demo(timing['output'], archived['output']) and
               timing['base'] == rebuilt_base['output'] and timing['external_base_receipt'] == base_ref and
               timing['trace'] == trace_ref and timing['source'] == source and
               timing['original_events_unchanged'] is True and
               timing['original_event_count'] == archived['original_event_count'] and
               timing['resident_written_fields_verified'] == archived['resident_written_fields_verified'] and
               timing['temporary_raw_exports_retired'] and timing['schedule_retired'] and
               pin_demo(target['path']) == target,
               'Rebuilt weapon timing differs from the audited timeline')
    return base_ref, timing_ref, trace_ref, timing['output']


def replay(source, plan_ref, plan, out, *, rebuild_timing=False):
    timing, model, closure, publication, timeline, event_count = checked_inputs(source, plan)
    agent_writer = checked_writer(model['scheduler'], AGENT_WRITER)
    body_writer = checked_writer(publication['writer'], BODY_WRITER)
    skeletons = installed_rows(read_retained(plan['skeletons']))
    playback = checked_playback(publication['candidate'], Path(plan['playback']['path']), Path(plan['seeks']['path']))
    io.require(playback['report'] == plan['playback'] and playback['plan'] == plan['seeks'] and
               playback['netcon'] == plan['netcon'], 'Native playback evidence changed')
    prediction = None
    if 'prediction_repair' in plan:
        from . import apply_current_weapon_prediction_v1 as prediction_stage
        prediction = prediction_stage.checked_inputs(source, publication['candidate'], plan['prediction_repair'])

    fresh_directory(out)
    out.mkdir()
    agent_dir = out/'agent-models'
    asset_demo = out/'asset-closed.dem'
    body_dir = out/'body'
    intermediate = [agent_dir/'candidate.dem', asset_demo]
    if rebuild_timing:
        intermediate += [out/'schema-base/candidate.dem', out/'weapon-timing/pilot.dem']
    final = body_dir/'candidate.dem'
    prediction_demo = out/'weapon-prediction/candidate.dem'
    success = False
    try:
        timing_ref, receiver = plan['timing'], timing['output']
        trace_ref = timing['trace']
        base_ref = None
        if rebuild_timing:
            base_ref, timing_ref, trace_ref, receiver = regenerate_timing(source, timing, out)
        io.require(pin_demo(receiver['path']) == receiver, 'Weapon timing receiver changed')
        agents.main([receiver['path'], '--scheduler', agent_writer, '--out', str(agent_dir)])
        agent_ref, rebuilt = document(agent_dir/'result.json')
        io.require(same_demo(rebuilt['output'], model['output']) and
                   rebuilt['model_creates'] == model['model_creates'] and rebuilt['pawns'] == model['pawns'],
                   'Rebuilt agent models differ from the checked receiver')
        data, changed, added = close_assets(read_demo(intermediate[0]), skeletons, timeline['checkpoints'])
        asset_demo.write_bytes(data)
        del data
        asset_ref = pin_demo(asset_demo)
        io.require(same_demo(asset_ref, closure['output']) and
                   changed == closure['changed_frames'] and added == closure['added_entries'],
                   'Rebuilt asset table differs from the checked receiver')
        publish.main(['--timeline', plan['timeline']['path'], '--join', publication['join']['path'],
                      '--checkpoint', publication['physical_checkpoint']['path'], '--writer', body_writer,
                      '--writer-sha256', BODY_WRITER, '--receiver', str(asset_demo), '--out', str(body_dir)])
        body_ref, body = document(body_dir/'result.json')
        output = pin_demo(final)
        io.require(same_demo(output, publication['candidate']) and output == body['candidate'] and
                   body['join'] == publication['join'] and body['physical_checkpoint'] == publication['physical_checkpoint'],
                   'Rebuilt candidate differs from the native-tested body publication')
        prediction_report = None
        if prediction is not None:
            output, prediction_report = prediction_stage.apply(output, prediction, prediction_demo.parent)
            intermediate.append(final)
            final = prediction_demo
            playback = prediction['playback']
        original_events = event_rows(Path(source['path']))
        io.require(len(original_events) == event_count and original_events == event_rows(final),
                   'Original events changed during the current-body build')
        light_report = out/'light-probe-binding.json'
        light_probes.main([str(final), '--sha256', output['sha256'], '--out', str(light_report)])
        inputs = [plan_ref, *[ref for name, ref in plan.items() if name != 'schema'],
                  publication['join'], publication['physical_checkpoint'], playback['executable'],
                  playback['steam_inf'], model['scheduler'], publication['writer']]
        if prediction is not None:
            inputs += [prediction['plan'][key] for key in ('deadline', 'pose', 'playback', 'seeks')]
            inputs += [prediction['deadline']['writer'], playback['netcon']]
        io.require(all(io.pin(ref['path']) == ref for ref in inputs) and
                   pin_demo(source['path']) == source and pin_demo(receiver['path']) == receiver,
                   'A current-body build input changed')
        receipt = dict(schema='current-body-upgrade.v1', producer=io.pin(__file__), plan=plan_ref,
                       source=source, timing=timing_ref, timing_reference=plan['timing'], schema_base=base_ref,
                       timing_regenerated=rebuild_timing, timing_trace=trace_ref, timing_output=receiver,
                       agent_repair=agent_ref,
                       asset_closure=dict(output=asset_ref, changes=changed, added_entries=added),
                       body_publication=body_ref, body_readback=plan['readback'], output=output,
                       light_probe_binding=io.pin(light_report),
                       preserved_events=event_count, recipe_publications=body['recipe_publications'],
                       native_playback=playback, native_playback_qualified=True, native_pose_qualified=False,
                       frames_saved=0, conversion_qualified=False, promoted=False)
        if prediction_report is not None:
            receipt['weapon_prediction'] = prediction_report
        for path in intermediate:
            retire(path, out)
        receipt['intermediate_demos_retired'] = True
        path = out/'upgrade-receipt.json'
        path.write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf8')
        success = True
        return path, output
    finally:
        if not success:
            for path in dict.fromkeys((*intermediate, final, prediction_demo)):
                if path.is_file():
                    retire(path, out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('demo', type=Path, help='Original 14055/10231 de_nuke demo')
    parser.add_argument('--current-body-chain', required=True, type=Path, metavar='PLAN',
                        help='Verified body plan with optional native-tested weapon prediction repair')
    parser.add_argument('--regenerate-timing', action='store_true',
                        help='Rebuild the target schema, extract source timing and apply the generated trace')
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    source = pin_demo(args.demo)
    header = read_header(args.demo)
    io.require(legacy_build(header) and recorded_map(header) == 'de_nuke',
               'Current body replay requires a 14055/10231 de_nuke demo')
    plan_ref, plan = document(args.current_body_chain)
    try:
        receipt, output = replay(source, plan_ref, plan, args.out, rebuild_timing=args.regenerate_timing)
    except ValueError as error:
        parser.exit(1, f'Current body build failed: {error}\n')
    print(json.dumps(dict(receipt=io.pin(receipt), output=output)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
