"""Test alternate equivalent current/previous subtype bytes on settled knives."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import subprocess

from .animtask_context_codec_2000943_v1 import decode, encode_fields
from .audit_body_aim_candidate_v1 import audit
from .audit_continuous_aim_cache_cohort_v1 import compare_variant_packets
from .audit_continuous_aim_cache_native_v1 import cache_entry, task_fields
from .audit_external_player_state_v1 import class_id
from .audit_r22_aim_subtype_native_v1 import compare_pose, observations
from .build_continuous_aim_candidate_v1 import pose_payload, verify_poses
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .numeric_report_io_v1 import document
from .numeric_report_io_v3 import document as native_document
from .project_continuous_body_aim_v1 import io, pinned_document
from .source_state_deltas_v1 import expand, verify


def change_subtype(topology, payload, context):
    decoded = decode(topology, payload, context)
    fields = {f['name'].split('.aim.', 1)[1]: f for f in decoded['payload']['fields'] if '.aim.' in f['name']}
    def raw(name):
        return fields[name]['raw']
    io.require(raw('member97.raw3') == raw('member95.raw3') == 1 and raw('member90.raw8') == 0
               and raw('member98.raw5') == raw('member96.raw5') == 0 and
               (raw('member80.raw8') == 255 or raw('member94.raw1') == 1),
               'Settled, cache-independent canonical knife recipe required')
    mask = 0
    for name in ('member98.raw5', 'member96.raw5'):
        field = fields[name]
        io.require(field['width'] == 5, 'Exact typed subtype widths required')
        field['raw'] = 31
        mask |= 31 << field['offset']
    alternate = encode_fields(decoded['payload'])
    io.require(len(payload) == len(alternate) and
               int.from_bytes(payload, 'little') ^ int.from_bytes(alternate, 'little') == mask,
               'Only the two subtype fields may differ')
    return alternate


def build_control(args):
    fresh_directory(args.out)
    construction_ref, construction = document(args.construction)
    expanded = pinned_document(construction['emission_plan'])
    prior = pinned_document(expanded['prior_plan'])
    original = pinned_document(pinned_document(expanded['role_audit'])['original'])
    clock = [(r['label'], r['server_tick']) for r in original['clock']]
    baseline = construction['candidate']
    io.require(construction['previous_high1_payload_digests_preserved'] and pin_demo(baseline['path']) == baseline,
               'Exact expanded candidate required')
    writer, = [r for r in construction['dependencies'] if Path(r['path']).name == 'schedule-entity-fields-indexed.exe']
    io.require(io.pin(writer['path']) == writer, 'Writer changed')
    source = Path(baseline['path'])
    cid = class_id(source.read_bytes(), 'CCSPlayerPawn')
    context = construction['candidates_context']['high1']
    groups = defaultdict(set)
    for pawn, tick in args.point:
        groups[pawn].add(tick)
    io.require(sum(map(len, groups.values())) == len(args.point), 'Unique declared points required')
    args.out.mkdir()
    scopes, rows, writes, temporary = [], [], [], []
    raw_by_pawn = {}
    for pawn, ticks in sorted(groups.items()):
        now, = [a for a in expanded['actors'] if a['actor']['pawn'] == pawn]
        old, = [a for a in prior['actors'] if a['actor']['pawn'] == pawn]
        new_labels = {t for span in now['spans'] for t in range(span['first'], span['last']+1)}
        old_labels = {t for span in old['spans'] for t in range(span['first'], span['last']+1)}
        io.require(ticks <= new_labels-old_labels and now['additional_eligible_by_rule'].keys() ==
                   {'settled_knife_subtype_equivalence'}, 'Only new settled knife rows are admitted')
        serial = now['actor']['pawn_wire'] >> 14
        raw, = [r for r in construction['temporary_files'] if Path(r['path']).name == f'temporary-output-{pawn}.csv']
        io.require(io.pin(raw['path']) == raw, 'Exact checked pose export required')
        raw_by_pawn[pawn] = Path(raw['path'])
        actor_info, = [a for a in original['actors'] if a['actor'] == now['actor']]
        source_rows = pinned_document(actor_info['catalog'])
        verify(source_rows['records'], clock, source_rows['source_digest'], len(clock))
        source_state = {t: s for t, _, s in expand(source_rows['records'], clock) if t in ticks}
        with Path(raw['path']).open(newline='') as stream:
            for row in csv.DictReader(stream):
                label = int(row['tick'])
                if label not in ticks:
                    continue
                topology = bytes.fromhex(row['topology_hex'])
                canon = pose_payload(row)
                variant = change_subtype(topology, canon, context)
                handle = int(row['active_weapon_handle'])
                io.require(source_state[label]['m_hActiveWeapon'] == handle and row['life_state'] == '0',
                           'Expanded candidate held handle differs from the original')
                scopes.append((pawn, label, label))
                rows.append(dict(tick=label, pawn=pawn, serial=serial, slot=int(row['slot']),
                                 topology=topology, payload=variant, canonical=canon, held_handle=handle))
                for i, (a, b) in enumerate(zip(canon, variant, strict=True)):
                    if a != b:
                        writes.append(dict(tick=label, entity_index=pawn, class_id=cid, serial=serial,
                                           field_path=[9, 33, i], value=dict(type='u32', value=b)))
    io.require(len(rows) == len(args.point), 'Every requested subtype control point required')
    schedule = args.out/'temporary-schedule.json'
    schedule.write_text(json.dumps(dict(writes=writes)), encoding='utf8')
    alternate = args.out/'candidate.dem'
    result = subprocess.run([writer['path'], '--replace-existing-delta-writes', str(source), str(schedule), str(alternate)],
                            capture_output=True, timeout=180)
    (args.out/'scheduler.log').write_bytes(result.stdout+result.stderr)
    result.check_returncode()
    tools = Toolset()
    for pawn, raw in raw_by_pawn.items():
        exported = args.out/f'temporary-{pawn}.csv'
        temporary.append(exported)
        subprocess.run([str(tools.tool('demo-writer')), 'pose', str(alternate), '--entity', str(pawn),
                        '--from', '1', '--to', str(clock[-1][0]), '--output', str(exported)],
                       capture_output=True, check=True, timeout=180)
        verify_poses(raw, exported, {row['tick']: row for row in rows if row['pawn'] == pawn}, set())
    checks = audit(tools, source, alternate, rows, class_id=cid, target_version=65538, scopes=scopes,
                   last_tick=clock[-1][0], out=args.out)
    variants = dict(seeded=baseline, alternate=pin_demo(alternate))
    differences = compare_variant_packets(variants, [dict(endpoint=row['tick']) for row in rows])
    tools.check_unchanged()
    io.require(pin_demo(baseline['path']) == baseline and io.pin(args.construction) == construction_ref
               and io.pin(writer['path']) == writer, 'Construction or writer changed')
    report = dict(schema='settled-knife-subtype-control.2000947.v1', producer=io.pin(__file__),
                  construction=construction_ref, variants=variants, changed_packets=differences, checks=checks,
                  context=context, points=[dict(row, topology=row['topology'].hex(), payload=row['payload'].hex(),
                                               canonical=row['canonical'].hex()) for row in rows],
                  actors={str(a['actor']['pawn']): a['actor'] for a in expanded['actors'] if a['actor']['pawn'] in groups},
                  temporary_files=[io.pin(x) for x in temporary+[schedule]]+[checks['temporary_query']],
                  conversion_qualified=False)
    write_report(args.out/'result.json', report)


def write_report(path, report):
    with path.open('x', encoding='utf8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps(io.pin(path)))


def compare_native(args):
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase evidence required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    ref, control = document(args.control)
    io.require(control['schema'] == 'settled-knife-subtype-control.2000947.v1'
               and all(pin_demo(d['path']) == d for d in control['variants'].values()),
               'Exact offline subtype controls required')
    results = []
    native_refs = {}
    capture_environment = None
    for key, actor in control['actors'].items():
        points = {row['tick']: row for row in control['points'] if row['pawn'] == actor['pawn']}
        rows = {}
        for role, demo in control['variants'].items():
            path = args.captures/f'{key}-{role}'/'result.json'
            native_ref, native = native_document(path)
            native_refs[key+'-'+role] = native_ref
            environment = (native['runtime'], native['adapter_sources'])
            if capture_environment is None:
                capture_environment = environment
            io.require(environment == capture_environment, 'Same current runtime and reader sources required')
            selected = observations(native, demo, sorted(points), actor)
            io.require(native['observer_preroll_ticks'] == 8, 'Ordinary stepped phase required')
            for (label, a), sample in zip(selected.items(), native['samples'], strict=True):
                witness = sample['observer_preroll_witness']
                io.require(witness['start_label'] == label-8 and witness['target_label'] == label
                           and witness['ending_pause_verified'] and not witness['fast_seek_issued']
                           and witness['paused_start_barrier']['stable'], 'Exact eight-step history required')
                point = points[label]
                task_fields(a, point['canonical' if role == 'seeded' else 'payload'], control['context'])
                io.require(a['active_weapon_wire_handle'] == point['held_handle'], 'Held source knife differs')
            rows[role] = selected
        for label in sorted(points):
            a, b = (rows[role][label] for role in ('seeded', 'alternate'))
            aa, bb = (x['raw_clock'] for x in (a, b))
            io.require(a['weapon']['model_name'] == b['weapon']['model_name'], 'Knife model differs across roles')
            matched = all(aa[k] == bb[k] for k in ('tick_candidate', 'time_candidate'))
            entry_a, entry_b = (cache_entry(x, 7) for x in (a, b))
            graph, other = (x['animation']['pawn'] for x in (a, b))
            results.append(dict(pawn=actor['pawn'], label=label, matched_clock=matched, clock=aa,
                                held_handle=points[label]['held_handle'], model=a['weapon']['model_name'],
                                matched_epochs=all(graph[k] == other[k] for k in
                                    ('m_nServerGraphInstanceIteration', 'm_nServerSerializationContextIteration')),
                                equal_cache_locals=bool(entry_a.get('local_sha256')) and
                                    entry_a['local_sha256'] == entry_b.get('local_sha256'),
                                pawn_pose=compare_pose(a['pawn'], b['pawn']) if matched else None,
                                weapon_pose=compare_pose(a['weapon'], b['weapon']) if matched else None))
    io.require(all(io.pin(row['path']) == row for row in native_refs.values()) and io.pin(args.control) == ref,
               'Native evidence changed')
    write_report(args.out, dict(schema='native-settled-knife-subtype-control.2000947.v1', producer=io.pin(__file__),
                               control=ref, runs=native_refs,
                               comparisons=results, frames_saved=0, conversion_qualified=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(required=True)
    build = sub.add_parser('build')
    build.add_argument('--construction', type=Path, required=True)
    build.add_argument('--out', type=Path, required=True)
    build.add_argument('--point', type=int, nargs=2, action='append', required=True)
    build.set_defaults(run=build_control)
    compare = sub.add_parser('compare')
    for name in ('control', 'captures', 'out'):
        compare.add_argument('--'+name, type=Path, required=True)
    compare.set_defaults(run=compare_native)
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == '__main__':
    main()
