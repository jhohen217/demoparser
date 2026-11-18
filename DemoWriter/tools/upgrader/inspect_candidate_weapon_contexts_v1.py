"""Inspect encoded weapon state and equip age before choosing pose controls.

Modern candidate gameplay states are not original 14055 animation ground truth.
Unknown or absent weapon fields remain unknown; they never become idle defaults.
"""
import argparse
import collections
import json
import os
from pathlib import Path
import subprocess

from .current_capture_2000938 import destination_dockcase_v1 as io
from .current_toolset_v1 import Toolset
from .demo_file_io_v1 import pin_demo
from .audit_external_player_state_v1 import class_id
from .audit_running_pose_v1 import observed_weapon_classes, packet_server_clock, resident_path
from .checkpoint_field_observations_v1 import reconcile
from .external_cs2_upgrader_v1 import wire


def phases(active, states, clocks):
    result = []
    previous_handle = previous_state = None
    equip_start = state_start = None
    for tick, handle in sorted(active.items()):
        state = states.get((tick, handle))
        if handle != previous_handle or equip_start is None:
            equip_start = tick
        if handle != previous_handle or state != previous_state or state_start is None:
            state_start = tick
        result.append(dict(tick=tick, server_tick=clocks[tick], active_wire_handle=handle,
                           gameplay_state=state, equip_start_label=equip_start,
                           equip_age_server_ticks=clocks[tick]-clocks[equip_start],
                           state_start_label=state_start,
                           state_age_server_ticks=clocks[tick]-clocks[state_start]))
        previous_handle, previous_state = handle, state
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--demo', type=Path, required=True)
    parser.add_argument('--scope', type=int, nargs=3, action='append', required=True,
                        metavar=('PAWN', 'FIRST', 'LAST'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    source = pin_demo(args.demo)
    io.require(args.out.is_absolute() and args.out.is_relative_to(io.SCRATCH)
               and not args.out.exists(), 'Fresh Dockcase context report required')
    io.ordinary_path(args.out.parent, (io.SCRATCH,))
    io.require(1 <= len(args.scope) <= 10 and len({s[0] for s in args.scope}) == len(args.scope)
               and all(0 < pawn < 16384 and 2 <= first <= last <= 6500 and last-first <= 256
                       for pawn, first, last in args.scope), 'Distinct bounded actor scopes required')
    data = args.demo.read_bytes()
    packets = sorted({f[2] for f in wire.frames(data) if f[1] & ~64 in (7, 13) and f[2] >= 2})
    checkpoints = {f[2] for f in wire.frames(data) if f[1] & ~64 == 13}
    clock = {label: tick for tick, label in packet_server_clock(data, packets).items()}
    tools = Toolset()
    events = json.loads(subprocess.check_output([str(tools.tool('inspect-entity-events')),
                                               str(args.demo)], timeout=120))
    duplicates = []

    def fields(queries, stage):
        output = []
        for at in range(0, len(queries), 2048):
            path = args.out.with_suffix('.' + stage + '-' + str(at) + '.query.json')
            created = False
            try:
                with path.open('x', encoding='utf8', newline='') as stream:
                    created = True
                    json.dump(dict(queries=queries[at:at+2048]), stream)
                raw = subprocess.check_output([str(tools.tool('audit-entity-fields')),
                                               str(args.demo), str(path)], timeout=180)
                io.require(len(raw) < 16*1024**2, 'Bounded encoded field response required')
                rows, evidence = reconcile(json.loads(raw), checkpoints)
                duplicates.extend(dict(stage=stage, **e) for e in evidence)
                output.extend(rows)
            finally:
                if created and path.exists():
                    io.ordinary_path(path, (io.SCRATCH,))
                    subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                                    'Remove-Item -LiteralPath $env:WEAPON_CONTEXT_QUERY -ErrorAction Stop'],
                                   env={**os.environ, 'WEAPON_CONTEXT_QUERY': str(path)},
                                   check=True, capture_output=True)
        return output

    def u32(row):
        value = row['value']
        io.require(value.startswith('U32(') and value.endswith(')'), 'Typed encoded U32 required')
        return int(value[4:-1])

    pawn_class = class_id(data, 'CCSPlayerPawn')
    scopes = []
    for pawn, first, last in args.scope:
        creates = [e for e in events if e['kind'] == 'create' and e['entity'] == pawn
                   and e['class_id'] == pawn_class and e['tick'] <= first]
        io.require(creates, 'An observed actor creation must precede the scope')
        latest = max(e['tick'] for e in creates)
        serials = {e['serial'] for e in creates if e['tick'] == latest}
        io.require(len(serials) == 1, 'Unambiguous actor generation required')
        serial = next(iter(serials))
        birth = min(e['tick'] for e in creates if e['serial'] == serial)
        labels = [t for t in packets if max(2, birth) <= t <= last]
        io.require(labels and first in labels and last in labels, 'Recorded scope endpoints required')
        seed = fields([dict(tick=first, entity_id=pawn, serial=serial,
                            class_id=pawn_class, field_paths=[])], 'pawn-seed-'+str(pawn))
        active_path = resident_path(seed, 'm_hActiveWeapon')
        rows = fields([dict(tick=t, entity_id=pawn, serial=serial, class_id=pawn_class,
                            field_paths=[active_path]) for t in labels], 'held-'+str(pawn))
        active = {r['tick']: u32(r) for r in rows}
        io.require(len(rows) == len(active) == len(labels) and set(active) == set(labels)
                   and all(r['entity_id'] == pawn and r['serial'] == serial
                           and r['field_path'] == active_path for r in rows),
                   'Complete exact-generation actor history required')
        handles = {h for h in active.values() if 0 < h < 0xffffffff}
        classes = observed_weapon_classes(events, handles)
        paths = {}
        for handle, (cls, _) in classes.items():
            tick = next(t for t, h in sorted(active.items()) if h == handle)
            seed = fields([dict(tick=tick, entity_id=handle & 0x3fff, serial=handle >> 14,
                                class_id=cls, field_paths=[])], 'weapon-seed-'+str(handle))
            path = resident_path(seed, 'm_iWeaponGameplayAnimState', optional=True)
            if path is not None:
                paths[handle] = path
        queries = [dict(tick=t, entity_id=h & 0x3fff, serial=h >> 14, class_id=classes[h][0],
                        field_paths=[paths[h]]) for t, h in sorted(active.items()) if h in paths]
        rows = fields(queries, 'state-'+str(pawn))
        states = {}
        for row in rows:
            handle = (row['serial'] << 14) | row['entity_id']
            key = row['tick'], handle
            io.require(handle in paths and row['field_path'] == paths[handle]
                       and key not in states, 'Exact unique encoded action field required')
            states[key] = u32(row)
        history = phases(active, states, clock)
        selected = [dict(row, weapon_class=classes[row['active_wire_handle']][1]
                         if row['active_wire_handle'] in classes else None)
                    for row in history if first <= row['tick'] <= last]
        scopes.append(dict(pawn=pawn, serial=serial, first=first, last=last, rows=selected,
                           state_counts=dict(collections.Counter(str(r['gameplay_state']) for r in selected)),
                           prefix_packets_examined=len(labels)))
    tools.check_unchanged()
    io.require(pin_demo(args.demo) == source, 'Candidate changed during context inspection')
    result = dict(schema='candidate-weapon-action-contexts.v1', producer=io.pin(__file__),
                  source=source, tools=tools.receipt(), scopes=scopes,
                  identical_checkpoint_fields=duplicates, original_animation_ground_truth=False,
                  native_launched=False, conversion_qualified=False, promoted=False)
    with args.out.open('x', encoding='utf8', newline='') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps(dict(report=io.pin(args.out), scopes=[dict(pawn=w['pawn'],
                          state_counts=w['state_counts']) for w in scopes])))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
