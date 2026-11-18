"""Read actual packet motion from a closed planned-control recording.

Console command times only choose windows. All positions, angles, flags and
weapon identities below come from the untouched recording, without offsets.
This does not qualify native velocity, pose phase or a seam reference.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import statistics
import subprocess

from ..current_capture_2000938 import destination_dockcase_v1 as io
from ..current_toolset_v1 import Toolset
from ..demo_file_io_v1 import pin_demo
from ..audit_external_player_state_v1 import class_id
from ..audit_running_pose_v1 import motion_value, packet_server_clock, resident_path, source_kinematics
from ..checkpoint_field_observations_v1 import reconcile
from ..external_cs2_upgrader_v1 import wire
from ..inspect_source_motion_windows_v1 import REQUIRED, window_labels


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--timeline', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    tr, timeline = io.document(args.timeline)
    cr, control = io.document(timeline['control']['path'])
    io.require(cr == timeline['control'] and control['state'] == 'observations_collected'
               and control['owned_process_closed'] and control['process_exit_code'] == 0,
               'Closed exact recorded control required')
    source = timeline['source']
    io.require(source == control['recorded_demo'] and pin_demo(source['path']) == source,
               'Untouched same-source recording required')
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase motion report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    data = Path(source['path']).read_bytes()
    frames = wire.frames(data)
    packets = sorted({f[2] for f in frames if f[1] & ~64 in (7, 13) and f[2] >= 2})
    checkpoints = {f[2] for f in wire.frames(data) if f[1] & ~64 == 13}
    schedules = [(w, window_labels(packets, w['rows'][0]['tick'], w['rows'][-1]['tick']))
                 for w in timeline['windows']]
    wanted = sorted({t for _, labels in schedules for t in labels})
    io.require(1 <= len(schedules) <= 48 and 1 <= len(wanted) <= 8192,
               'Bounded recorded control motion windows required')
    local = control['local_player']
    pawn, serial = local['pawn_index'], local['pawn_wire_handle'] >> 14
    cid = class_id(data, 'CCSPlayerPawn')
    tools = Toolset()
    reconciled = []

    def fields(queries, phase):
        path = args.out.with_suffix('.' + phase + '-query.json')
        created = False
        try:
            with path.open('x', encoding='utf8', newline='') as handle:
                created = True
                json.dump(dict(queries=queries), handle)
            raw = subprocess.check_output([str(tools.tool('audit-entity-fields')),
                                           source['path'], str(path)], timeout=180)
            io.require(len(raw) < 16 * 1024**2, 'Bounded motion field response required')
            rows, evidence = reconcile(json.loads(raw), checkpoints)
            reconciled.extend(dict(phase=phase, **entry) for entry in evidence)
            return rows
        finally:
            if created and path.exists():
                io.ordinary_path(path, (io.SCRATCH,))
                subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                                'Remove-Item -LiteralPath $env:CONTROL_MOTION_QUERY -ErrorAction Stop'],
                               env={**os.environ, 'CONTROL_MOTION_QUERY': str(path)},
                               check=True, capture_output=True)

    def query(tick, paths):
        return dict(tick=tick, entity_id=pawn, serial=serial, class_id=cid, field_paths=paths)

    seed = fields([query(wanted[0], [])], 'seed')
    paths = {name: resident_path([r for r in seed if 'CBodyComponent' in r['field_name']]
                                 if name.startswith(('m_cell', 'm_vec')) or name == 'm_angRotation'
                                 else seed, name) for name in REQUIRED}
    duck = resident_path(seed, 'm_flDuckAmount', optional=True)
    if duck is not None:
        paths['m_flDuckAmount'] = duck
    by_path = {tuple(path): name for name, path in paths.items()}
    rows = fields([query(t, list(paths.values())) for t in wanted], 'motion')
    motion = collections.defaultdict(dict)
    for row in rows:
        name = by_path.get(tuple(row['field_path']))
        io.require(row['entity_id'] == pawn and row['serial'] == serial
                   and row['class_id'] == cid and row['tick'] in wanted
                   and name is not None and name not in motion[row['tick']],
                   'Exact generation and unique motion field required')
        motion[row['tick']][name] = motion_value(name, row['value'])
    io.require(set(motion) == set(wanted) and all(set(v) == set(paths) for v in motion.values()),
               'Every requested source motion field required')
    clock = {label: tick for tick, label in packet_server_clock(data, wanted).items()}
    io.require(set(clock) == set(wanted), 'Every explicit recorded packet clock required')
    windows = []
    for window, labels in schedules:
        identities = {r['tick']: r for r in window['rows']}
        selected = [dict(tick=t, previous_packet_label=previous, server_tick=clock[t],
                         source_motion=motion[t], recorded_weapon=identities[t],
                         source_kinematics=source_kinematics(motion[t], motion[previous],
                                                            clock[t] - clock[previous]))
                    for previous, t in zip(labels, labels[1:])]
        windows.append(dict(case=window['case'], repeat=window['repeat'], rows=selected))
    tools.check_unchanged()
    io.require(io.pin(args.timeline) == tr and io.pin(cr['path']) == cr
               and pin_demo(source['path']) == source, 'Recorded motion inputs changed')
    report = dict(schema='recorded-planned-control-motion.2000946.v1', producer=io.pin(__file__),
                  checkpoint_reconciler=io.pin(Path(__file__).parents[1] / 'checkpoint_field_observations_v1.py'),
                  timeline=tr, control=cr, source=source, tools=tools.receipt(),
                  pawn=pawn, pawn_wire_handle=local['pawn_wire_handle'], source_field_paths=paths,
                  windows=windows, identical_checkpoint_fields=reconciled, offset_fitted=False,
                  native_velocity_qualified=False, seam_reference_qualified=False,
                  conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    summary = [dict(case=w['case'], repeat=w['repeat'], packet_rows=len(w['rows']),
                    median_planar_step=statistics.median(r['source_kinematics']['planar_step_per_server_tick']
                                                        for r in w['rows'])) for w in windows]
    print(json.dumps(dict(report=io.pin(args.out), windows=summary)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
