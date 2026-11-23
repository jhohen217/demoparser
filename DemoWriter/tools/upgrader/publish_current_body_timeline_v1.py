"""Publish a checked current-format body timeline on exact pawn lifetimes."""

import argparse
from bisect import bisect_left
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from augment_ag2_schema import name_of, one, sendtable, unpack

from .apply_bounded_timing_timeline_v1 import retire
from .audit_external_player_state_v1 import class_id as demo_class_id
from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .dockcase_output_path_v1 import fresh_directory
from .external_cs2_upgrader_v1 import event_rows, read_header, wire
from .numeric_report_io_v1 import document
from .task_resource_index_map_v2 import DEFAULT_PROFILE


# Native 14200 recordings use 2. Compatibility playback of older files can
# map their legacy wire enum 4 to 2, so do not copy that old wire value.
CURRENT_AG2_MODE = 2
FIELDS = dict(algorithm='m_nAnimationAlgorithm', linked='m_vecSecondarySkeletons',
              graph='m_hGraphDefinitionAG2', slots='m_SerializePoseRecipeAG2Slots',
              payload='m_SerializePoseRecipeAG2Dynamic', active='m_nSerializePoseRecipeAG2ActiveSlot',
              version='m_nSerializePoseRecipeVersionAG2', graph_iteration='m_nServerGraphInstanceIteration',
              context_iteration='m_nServerSerializationContextIteration', primary='m_primaryGraphId',
              link_names='m_vecSecondarySkeletonSlotIDs')


def body_paths(data):
    symbols, _, descriptors, serializers = unpack(sendtable(data)[0])

    def resolve(serializer, names):
        indices = []
        for tag, kind, value, _ in wire.fields(serializers[serializer][1]):
            if tag != 3:
                continue
            if kind == 0:
                indices.append(value)
            else:
                io.require(kind == 2, 'Unsupported serializer field index encoding')
                cursor = 0
                while cursor < len(value):
                    index, cursor = wire.varint(value, cursor)
                    indices.append(index)
        matches = {}
        for ordinal, index in enumerate(indices):
            field = descriptors[index]
            name = name_of(field, symbols)
            if name in names:
                io.require(name not in matches, 'Duplicate body serializer field: '+name)
                matches[name] = (ordinal, field)
        io.require(matches.keys() == names, 'Complete body serializer fields required')
        return matches

    parent, descriptor = resolve(('CCSPlayerPawn', 0), {'CBodyComponent'})['CBodyComponent']
    version = next((value for tag, kind, value, _ in wire.fields(descriptor) if (tag, kind) == (8, 0)), 0)
    children = resolve((symbols[one(descriptor, 7)], version), set(FIELDS.values()))
    return {key: [parent, children[name][0]] for key, name in FIELDS.items()}


def read_recipes(plan, phases, join):
    io.require(join['actors'] and all(not row['disagreements'] for row in join['actors']),
               'Every scheduled row must match the receiver life and active weapon')
    joined = {(a['pawn'], a['serial']): a['counts']['exact'] for a in join['actors']}
    explicit_labels = {row['label'] for row in phases['recipes']}
    actor_frames = {}
    for actor in plan['actors']:
        pawn, serial = actor['pawn'], actor['serial']
        timeline = actor['timeline']
        io.require(io.pin(timeline['path']) == timeline, 'Compiled pawn timeline changed')
        with gzip.open(timeline['path'], 'rt', encoding='utf8') as stream:
            records = json.load(stream)
        io.require(len(records) == joined[pawn, serial] == actor['counts']['translated'],
                   'Receiver join does not cover the complete compiled timeline')
        actor_frames[pawn] = (serial, [dict(row, packet_role='checkpoint' if row['checkpoint_at_label'] else 'ordinary')
                                      for row in records if row['label'] not in explicit_labels])
    for row in phases['recipes']:
        io.require(row['status'] in ('empty', 'translated') and row['packet_role'] in ('ordinary', 'checkpoint')
                   and row['label'] in plan['checkpoints'],
                   'Physical checkpoint needs resolved recipe and held generation')
        if row['status'] == 'translated':
            actor_frames[row['pawn']][1].append(row)
    return actor_frames


def actor_writes(frames, pawn, serial, class_id, paths, graph_id, create, create_sites, checkpoint_labels,
                 *, compact_vectors=False):
    previous = {}
    topology_pool = {}
    previous_epoch = None
    previous_create = None
    for row in sorted(frames, key=lambda r: (r['label'], r['packet_role'] == 'checkpoint')):
        label, role = row['label'], row['packet_role']
        is_create = (pawn, serial, label, role) in create_sites
        io.require(is_create or role == 'ordinary', 'Checkpoint recipe has no matching physical pawn create')
        if is_create != create:
            continue
        if is_create:
            recipe = tuple(row[key] for key in ('server_tick', 'active_slot', 'topology', 'payload',
                                                'recipe_version', 'graph_iteration', 'context_iteration', 'active_weapon'))
            if previous_create is not None and previous_create[0] == label:
                io.require(previous_create[1] == recipe, 'Same-label body creates need identical recipe bytes and metadata')
                continue
            previous_create = label, recipe
        epoch = bisect_left(checkpoint_labels, label)
        if is_create or previous_epoch != epoch:
            previous.clear()
            topology_pool.clear()
        previous_epoch = epoch
        slot, clock = row['active_slot'], row['server_tick']
        topology, payload = bytes.fromhex(row['topology']), bytes.fromhex(row['payload'])
        io.require(0 <= slot < 16 and 0 < len(topology) <= 128 and 4 <= len(payload) <= 512 and
                   0 < clock < 1 << 32 and int.from_bytes(payload[:4], 'little') == clock,
                   'Compiled body vector or clock differs')

        def write(path, kind, value):
            return dict(tick=label, entity_index=pawn, class_id=class_id, serial=serial,
                        field_path=path, value=dict(type=kind, value=value))

        held = row['active_weapon']
        has_weapon = 0 < held < 0xffffffff
        fields = dict(algorithm=('u32', CURRENT_AG2_MODE), graph=('u64', graph_id), primary=('u64', graph_id),
                      linked=('u32', int(has_weapon)), slots=('u32', 16), active=('u32', slot),
                      version=('i32', row['recipe_version']), graph_iteration=('i32', row['graph_iteration']),
                      context_iteration=('i32', row['context_iteration']), link_names=('u32', 1))
        for key, (kind, value) in fields.items():
            if previous.get(key) != value:
                yield write(paths[key], kind, value)
                previous[key] = value
        if not previous.get('link_name_set'):
            yield write([*paths['link_names'], 0], 'string', 'active_weapon')
            previous['link_name_set'] = True
        if has_weapon and previous.get('held') != held:
            yield write([*paths['linked'], 0], 'u32', held)
        previous['held'] = held
        if topology_pool.get(slot) != topology:
            yield write([*paths['slots'], slot, 0], 'binaryblock', list(topology))
            topology_pool[slot] = topology
        if compact_vectors:
            yield write(paths['payload'], 'bytevector', list(payload))
        else:
            yield write(paths['payload'], 'u32', len(payload))
            for index, value in enumerate(payload):
                yield write([*paths['payload'], index], 'u32', value)


def apply_pass(writer, source, output, plan_path, actors, class_id, paths, graph_id, create,
               create_sites, checkpoint_labels, *, compact_vectors=False):
    count = wire_fields = 0
    with plan_path.open('x', encoding='utf8') as stream:
        stream.write('{"writes":[')
        for pawn, (serial, frames) in sorted(actors.items()):
            for row in actor_writes(frames, pawn, serial, class_id, paths, graph_id, create,
                                    create_sites, checkpoint_labels, compact_vectors=compact_vectors):
                if count:
                    stream.write(',')
                stream.write(json.dumps(row, separators=(',', ':')))
                count += 1
                wire_fields += 1
                if row['value']['type'] == 'bytevector':
                    wire_fields += len(row['value']['value'])
        stream.write(']}\n')
    flag = '--create-only' if create else '--replace-existing-delta-writes'
    result = subprocess.run([writer['path'], flag, str(source), str(plan_path), str(output)],
                            capture_output=True, text=True, timeout=900)
    io.require(result.returncode == 0 and result.stdout.startswith(f'applied {count} scheduled entity-field writes;'),
               'Scheduled body write failed: ' + result.stderr[-1000:])
    return wire_fields


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('timeline', 'join', 'checkpoint', 'writer', 'out'):
        p.add_argument('--'+name, required=True, type=Path)
    p.add_argument('--receiver', type=Path, help='Rebuilt receiver with the audited byte identity')
    p.add_argument('--writer-sha256', required=True)
    p.add_argument('--compact-vectors', action='store_true',
                   help='Schedule each AG2 payload as one byte vector with the indexed writer')
    a = p.parse_args(argv)
    fresh_directory(a.out)
    timeline_ref, plan = document(a.timeline)
    join_ref, join = document(a.join)
    phase_ref, phases = document(a.checkpoint)
    writer = io.pin(a.writer)
    io.require(writer['sha256'] == a.writer_sha256.upper(), 'Exact reviewed indexed writer required')
    receiver = pin_demo(a.receiver or join['receiver']['path'])
    io.require(plan['schema'] == 'compiled-current-body-timeline.v1' and join['timeline_plan'] == timeline_ref
               and join['receiver'] == phases['receiver']
               and dict(receiver, path=join['receiver']['path']) == join['receiver']
               and phases['source'] == plan['donor'],
               'Exact typed timeline, receiver join and physical checkpoints required')
    original, data = Path(receiver['path']), Path(receiver['path']).read_bytes()
    header = read_header(original)
    io.require((header[2], header[13]) == (14200, 10231), 'Source-built 14200 receiver required')
    paths = body_paths(data)
    class_id = demo_class_id(data, 'CCSPlayerPawn')
    frames = [(f[1] & ~64, f[2]) for f in wire.frames(data) if f[1] & ~64 in (7, 13)]
    seen = Counter(frames)
    checkpoint_labels = sorted(t for kind, t in frames if kind == 13)
    io.require(checkpoint_labels == plan['checkpoints'], 'Receiver checkpoint labels differ')
    explicit_labels = {r['label'] for r in phases['recipes']}
    io.require(all(seen[7, t] == seen[13, t] == 1 and frames.index((7, t)) < frames.index((13, t))
                   for t in explicit_labels), 'Physical checkpoint order differs')
    actors = read_recipes(plan, phases, join)
    io.require(all(seen[(13 if r['packet_role'] == 'checkpoint' else 7, r['label'])] == 1
                   for _, fr in actors.values() for r in fr), 'Every recipe needs one physical receiver frame')
    tools = Toolset()
    lifecycle = json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')), str(original)], timeout=180))
    create_sites = {(row['entity'], row['serial'], row['tick'], 'checkpoint' if row['checkpoint'] else 'ordinary')
                    for row in lifecycle if row['kind'] == 'create' and row['class_id'] == class_id}
    _, resource_map = io.document(DEFAULT_PROFILE)
    graph_id = int(resource_map['graph_resource_id_hex'], 16)
    del data
    a.out.mkdir()
    candidate = a.out / 'candidate.dem'
    with TemporaryDirectory(prefix='body-schedules-', dir=a.out) as temporary:
        scratch = Path(temporary)
        staged = scratch / 'checkpoint-seeded.dem'
        try:
            creates = apply_pass(writer, original, staged, scratch/'creates.json', actors, class_id, paths, graph_id,
                                 True, create_sites, checkpoint_labels, compact_vectors=a.compact_vectors)
            updates = apply_pass(writer, staged, candidate, scratch/'updates.json', actors, class_id, paths, graph_id,
                                 False, create_sites, checkpoint_labels, compact_vectors=a.compact_vectors)
        finally:
            for path in scratch.iterdir():
                retire(path, scratch)
    events = event_rows(original)
    io.require(events == event_rows(candidate), 'Source events changed during body publication')
    for args in (['verify'], ['roundtrip', '--limit', '100000000', '--include-full-packets']):
        run = subprocess.run([str(tools.tool('demo-writer')), *args, str(candidate)], check=True,
                             capture_output=True, timeout=300)
        (a.out/(args[0]+'.log')).write_bytes(run.stdout+run.stderr)
    tools.check_unchanged()
    io.require(pin_demo(original) == receiver and io.pin(a.writer) == writer, 'Body publishing inputs changed')
    result = dict(schema='published-current-body-timeline.v1', producer=io.pin(__file__), writer=writer,
                  source=receiver, candidate=pin_demo(candidate), timeline=timeline_ref, join=join_ref,
                  physical_checkpoint=phase_ref, actor_count=len(actors),
                  recipe_publications=sum(len(fr) for _, fr in actors.values()), create_field_writes=creates,
                  ordinary_field_writes=updates, events_exact=len(events), frames_saved=0,
                  native_qualified=False, promoted=False)
    (a.out/'result.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
