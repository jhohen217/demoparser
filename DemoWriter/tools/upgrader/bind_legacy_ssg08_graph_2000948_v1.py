"""Bind a reviewed SSG 08 graph to every observed source hold label."""

import argparse
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .apply_bounded_timing_timeline_v1 import retire
from .apply_grounded_fade_cohort_v1 import dump
from .build_legacy_timing_timeline_pilot_v1 import external_timing_base
from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .extract_legacy_action_intents_v1 import scalar, serializer_paths
from .numeric_report_io_v1 import document
from .plan_source_weapon_probes_v1 import class_and_packet_index
from .stream_entity_audit_v1 import read_json_lines, run, write_query_groups
from .weapon_model_resources_v1 import read_vpk_entry, vpk_entries


CLASS_NAME = 'CWeaponSSG08'
MODEL = 'weapons/models/ssg08/weapon_snip_ssg08.vmdl_c'
FIELDS = ('m_hModel', 'm_MeshGroupMask', 'm_iItemDefinitionIndex', 'm_nSubclassID')


def load(ref):
    actual, value = document(ref['path'])
    io.require(actual == ref, 'Binding input changed: ' + ref['path'])
    return value


def observed_labels(ticks, start, end):
    return ticks[bisect_left(ticks, start):bisect_right(ticks, end)]


def read_fields(out, role, demo, points, schema_reader, resident_auditor, *, opening_checkpoint=False):
    classes, labels = class_and_packet_index(demo['path'], include_opening_checkpoint=opening_checkpoint)
    io.require({t for t, _ in points} <= set(labels), 'SSG 08 hold labels absent in ' + role)
    cls = classes[CLASS_NAME]
    paths = serializer_paths(schema_reader['path'], demo['path'], CLASS_NAME, FIELDS)
    io.require(set(paths) == set(FIELDS), 'Full SSG 08 graph operands required in ' + role)
    names = {tuple(v): k for k, v in paths.items()}
    query = out/(role + '-queries.jsonl')
    with query.open('x', encoding='utf-8') as stream:
        write_query_groups(stream, (dict(tick=t, entity_id=handle & 16383, serial=handle >> 14,
            class_id=cls, field_paths=list(paths.values())) for t, handle in sorted(points)))
    values = defaultdict(dict)
    repeats = 0
    command = [resident_auditor['path'], demo['path'], str(query)]
    with closing(run(command, out/(role + '-audit.log'), timeout=240, decode=read_json_lines)) as rows:
        for row in rows:
            key = row['tick'], row['entity_id'] | row['serial'] << 14
            io.require(key in points and row['class_id'] == cls, 'Graph operand outside exact SSG 08 generation')
            name = names[tuple(row['field_path'])]
            value = scalar(row['value'])
            if name in values[key]:
                io.require(values[key][name] == value, 'Sequential and checkpoint graph operands differ')
                repeats += 1
            values[key][name] = value
    io.require(values.keys() == points and all(row.keys() == paths.keys() for row in values.values()),
               'Incomplete dense graph operands in ' + role)
    retire(query, out)
    return values, dict(serializer_paths=paths, exact_labels=len(values), identical_checkpoint_duplicates=repeats)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('signals', 'base-build', 'model-payload', 'clock-comparison', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    fresh_directory(args.out)
    signal_ref, signals = document(args.signals)
    intents = load(signals['intents'])
    base_ref, build = document(args.base_build)
    clock_ref, comparison = document(args.clock_comparison)
    proof = load(comparison['control'])
    legacy = load(proof['legacy_build'])
    trace = load(legacy['trace'])
    model_ref, model = document(args.model_payload)
    proof_ref = trace['proof']
    graph = load(proof_ref)
    source = signals['source']
    if build.get('schema') == 'source-built-timing-timeline-pilot.v1':
        io.require(build['original_events_unchanged'], 'Timing base must preserve original events')
        target = build['base']
        schema_reader, resident = build['schema_reader'], build['resident_auditor']
    else:
        target = external_timing_base(build, signals)
        schema_reader, resident = signals['schema_reader'], signals['resident_auditor']
        io.require(all(operand == intents['extra_tools'][name] for name, operand in (
            ('schema_reader', schema_reader), ('resident_auditor', resident))),
            'Public base binding needs matching source extraction tools')
    prior_auditor = resident
    if not Path(resident['path']).is_file() or io.pin(resident['path']) != resident:
        from .upgrade_weapon_timing_v1 import retained_resident_auditor, reviewed_resident_auditor

        resident = reviewed_resident_auditor()
        io.require(retained_resident_auditor(prior_auditor, resident), 'Reviewed equivalent resident reader required')
    io.require(build['source'] == intents['source'] == source and
               pin_demo(source['path']) == source and pin_demo(target['path']) == target and
               signals['schema'] == 'legacy-timing-signals.v1' and signals['sparse_roundtrip_exact'] and
               not intents['unresolved_hold_generations'] and signals['controller_conflict_count'] == 0 and
               all(io.pin(p['path']) == p for p in (schema_reader, resident)), 'Checked source and target required')
    vpk = io.GAME/'csgo/pak01_dir.vpk'
    installed, directory = io.opened(vpk, keep=True)
    io.require(model['resource'] == MODEL and Path(model['vpk']['path']) == vpk and model['vpk'] ==
               graph['resource_bank']['environment']['vpk'] and
               comparison['results']['legacy-child']['position_response_labels'] and
               not comparison['results']['stock-child']['position_response_labels'],
               'Installed SSG 08 model and verified legacy branch control required')
    entries, data_start = vpk_entries(directory)
    _, payload = read_vpk_entry(vpk, data_start, entries[MODEL])
    matches = payload == model['payload'] if installed == model['vpk'] else payload['sha256'] == model['payload']['sha256']
    io.require(matches, 'Installed SSG 08 model payload changed')
    actor, = trace['actors']
    previous_recipes = load(actor['trace'])['recipes']
    original_handle, = {row['handle'] for row in previous_recipes}
    _, converted_operands = trace['operands']
    operand_witness = load(converted_operands)
    operands, = {tuple(row['operands'][name] for name in FIELDS) for row in operand_witness['rows']
                 if row['handle'] == original_handle}
    expected = dict(zip(FIELDS, operands, strict=True))
    io.require(expected['m_iItemDefinitionIndex'] == 40 and expected['m_MeshGroupMask'] == 2,
               'Verified legacy item and mesh group required')
    ticks = signals['observed_ticks']
    io.require(ticks == sorted(set(ticks)), 'Ordered unique source timing observations required')
    holds = [h for h in intents['hold_intervals']
             if h['weapon_generation'] and h['weapon_generation']['class_name'] == CLASS_NAME]
    io.require(holds, 'No observed SSG 08 holds in these source signals')
    points = {(t, h['handle']) for h in holds for t in observed_labels(ticks, h['start'], h['end'])}
    args.out.mkdir()
    opening_checkpoint = 1 in signals['checkpoints']
    source_values, source_read = read_fields(args.out, 'source', source, points, schema_reader, resident,
                                             opening_checkpoint=opening_checkpoint)
    target_values, target_read = read_fields(args.out, 'target', target, points, schema_reader, resident,
                                             opening_checkpoint=opening_checkpoint)
    stock_operands = expected | {'m_MeshGroupMask': 1}
    stock_meshes = bool(points) and all(source_values[key] == target_values[key] == stock_operands for key in points)
    branch = graph['legacy_branch']
    if stock_meshes:
        stock = load(graph['stock_proof'])
        io.require(stock['passed'] and stock['branch'] == graph['stock_branch']
                   and len({row['source']['sha256'] for row in stock['results']}) >= 2,
                   'Two distinct stock SSG 08 scope controls required')
        expected = stock_operands
        branch = graph['stock_branch']
    bound = []
    rejected = []
    for h in holds:
        observed = observed_labels(ticks, h['start'], h['end'])
        same = all(source_values[t, h['handle']] == target_values[t, h['handle']] == expected for t in observed)
        row = dict(pawn_wire=h['pawn_wire'], handle=h['handle'], start=h['start'], end=h['end'],
            observations=len(observed), checkpoints=observed_labels(signals['checkpoints'], h['start'], h['end']))
        if same and observed:
            bound.append(row)
        else:
            rejected.append(row)
    io.require(pin_demo(source['path']) == source and pin_demo(target['path']) == target and
               io.pin(vpk) == installed, 'Input changed during graph binding')
    result = dict(schema=('stock-ssg08-dense-graph-bindings.2000948.v1' if stock_meshes
                          else 'legacy-ssg08-dense-graph-bindings.2000948.v1'),
        producer=io.pin(__file__), signals=signal_ref, source=source, target=target, base_build=base_ref,
        motion_clock_evidence=clock_ref, model_evidence=model_ref, graph_evidence=proof_ref, branch=branch,
        source_read=source_read, target_read=target_read,
        bound=bound, rejected=rejected, compact_numeric_only=True, conversion_qualified=False)
    if stock_meshes:
        result.update(stock_operands=expected, stock_scope_proof=graph['stock_proof'])
    else:
        result['legacy_operands'] = expected
    if installed != model['vpk']:
        result.update(installed_vpk=installed, installed_model=payload)
    if resident != prior_auditor:
        result['resident_auditor'] = resident
    print(dump(args.out/'bindings.json', result))
    print(dict(bound=len(bound), rejected=len(rejected), labels=sum(h['observations'] for h in bound)), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
