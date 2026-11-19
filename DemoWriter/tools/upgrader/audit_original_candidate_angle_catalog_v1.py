"""Offline original/candidate packet clocks and independent typed angle catalogs.

The original fields remain authoritative. A matching converted catalog is a
preservation check, never the source of expected native playback values.
"""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import uuid

from .current_capture_2000938 import destination_dockcase_v1 as io
from .demo_file_io_v1 import pin_demo
from .external_cs2_upgrader_v1 import wire
from .current_toolset_v1 import Toolset
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_components_v3 import resident_path, motion_value, packet_server_clock
from .audit_component_state_epochs_v1 import declared_interval
from .checkpoint_field_observations_v1 import reconcile
from .capture_source_roles_v1 import require_clock_correspondence


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('source-roster', 'candidate', 'out'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--pawn', type=int, required=True)
    parser.add_argument('--wire-handle', type=int, required=True)
    parser.add_argument('--first', type=int, required=True)
    parser.add_argument('--last', type=int, required=True)
    args = parser.parse_args(argv)
    rr, roster = io.document(args.source_roster)
    original = roster['source']
    candidate = pin_demo(args.candidate)
    io.require(pin_demo(original['path']) == original and original != candidate and
               args.wire_handle & 0x3fff == args.pawn and 2 <= args.first <= args.last <= 6500 and
               args.last-args.first < 128 and any([args.pawn, args.wire_handle] == actor[:2]
                   for episode in roster['episodes'] for actor in episode['actors']),
               'Exact original roster pawn generation and bounded original/candidate interval required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH) and not args.out.exists(),
               'Fresh Dockcase catalog comparison required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    tools = Toolset()
    catalogs = []
    retired_queries = []
    for identity in (original, candidate):
        data = Path(identity['path']).read_bytes()
        labels = sorted({f[2] for f in wire.frames(data) if f[1] & ~64 in (7,13) and f[2] >= 2})
        clock = packet_server_clock(data, labels)
        selected = list(range(args.first, args.last+1))
        io.require(set(selected) <= set(labels) and declared_interval(data)[0] == 1/64,
                   'Every requested recorded packet and unchanged interval required')
        cid = class_id(data, 'CCSPlayerPawn')
        checkpoints = {f[2] for f in wire.frames(data) if f[1] & ~64 == 13}
        def query(label, paths):
            return dict(tick=label, entity_id=args.pawn, serial=args.wire_handle >> 14, class_id=cid, field_paths=paths)
        def fields(queries):
            temporary = io.SCRATCH/('original-candidate-angles-'+uuid.uuid4().hex+'.json')
            try:
                with temporary.open('x', encoding='utf8', newline='') as stream:
                    json.dump(dict(queries=queries), stream)
                raw = subprocess.check_output([str(tools.tool('audit-entity-fields')), identity['path'], str(temporary)], timeout=120)
                io.require(len(raw) <= 4*1024**2, 'Bounded typed angle export required')
                values, duplicates = reconcile(json.loads(raw), checkpoints)
                retired_queries.append(dict(identity=io.pin(temporary), reconciliation=duplicates))
                return values
            finally:
                if temporary.exists():
                    io.ordinary_path(temporary, (io.SCRATCH,))
                    subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                        'Remove-Item -LiteralPath $env:ORIGINAL_CANDIDATE_ANGLE_QUERY -ErrorAction Stop'],
                        env={**os.environ, 'ORIGINAL_CANDIDATE_ANGLE_QUERY': str(temporary)}, check=True, capture_output=True)
        seed = fields([query(selected[0], [])])
        paths = {name: resident_path(seed, name) for name in ('m_angEyeAngles', 'm_angRotation')}
        rows = fields([query(t, list(paths.values())) for t in selected])
        values = {}
        for row in rows:
            name, = [name for name, path in paths.items() if path == row['field_path']]
            io.require(row['entity_id'] == args.pawn and row['serial'] == args.wire_handle >> 14 and
                       row['class_id'] == cid and row['tick'] in selected,
                       'Exact independently resolved source/candidate schema and pawn generation required')
            key = (row['tick'], name)
            io.require(key not in values, 'Unique original/candidate field sample required')
            values[key] = motion_value(name, row['value'])
        io.require(set(values) == {(tick, name) for tick in selected for name in paths}, 'Every typed angle sample required')
        catalogs.append(dict(demo=identity, pawn_class_id=cid, paths=paths, packet_clock=clock,
            values=[dict(label=tick, field=name, angles=value) for (tick, name), value in sorted(values.items())]))
    require_clock_correspondence(catalogs[0]['packet_clock'], catalogs[1]['packet_clock'])
    comparisons = [dict(label=a['label'], field=a['field'], original=a['angles'], candidate=b['angles'],
        f32_bit_exact=struct.pack('<3f', *a['angles']) == struct.pack('<3f', *b['angles']))
        for a, b in zip(catalogs[0]['values'], catalogs[1]['values'])]
    tools.check_unchanged()
    io.require(io.pin(args.source_roster) == rr and all(pin_demo(c['demo']['path']) == c['demo'] for c in catalogs),
               'Original/candidate inputs changed')
    result = dict(schema='original-candidate-angle-catalog-preservation.v1', producer=io.pin(__file__),
        source_roster=rr, original_source=original, native_candidate=candidate, catalogs=catalogs,
        comparisons=comparisons, tools=tools.receipt(), retired_queries=retired_queries,
        summary=dict(explicit_packet_clocks=len(catalogs[0]['packet_clock']), vectors=len(comparisons),
                     f32_bit_exact_vectors=sum(r['f32_bit_exact'] for r in comparisons)),
        original_is_reference=True, native_execution=False, source_clock_offset_fitted=False,
        source_pose_accuracy_qualified=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), summary=result['summary'])))


if __name__ == '__main__':
    main()
