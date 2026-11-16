"""Compare required original alive pawn state with a same-timeline conversion."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import tempfile
from .current_capture_2000938 import destination_dockcase_v1 as io
from .external_cs2_upgrader_v1 import wire, payload

NAMES = ['m_angEyeAngles', 'm_iHealth', 'm_lifeState', 'm_fFlags', 'm_hGroundEntity',
         *['CBodyComponentBaseAnimGraph.m_cell'+a for a in 'XYZ'],
         *['CBodyComponentBaseAnimGraph.m_vec'+a for a in 'XYZ'],
         'CBodyComponentBaseAnimGraph.m_hParent', 'CBodyComponentBaseAnimGraph.m_angRotation',
         'CCSPlayer_WeaponServices.m_hActiveWeapon', 'CCSPlayer_MovementServices.m_flDuckAmount']
KINDS = dict(zip(NAMES, ['VecXYZ', 'I32', 'U32', 'U32', 'U32',
                         'U32', 'U32', 'U32', 'F32', 'F32', 'F32',
                         'U32', 'VecXYZ', 'U32', 'F32'], strict=True))


def class_id(data, name):
    rows = []
    for f in wire.frames(data):
        if f[1] & ~64 != 5:
            continue
        for n, w, item, raw in wire.fields(payload(f)):
            if w != 2:
                continue
            fields = {n: v for n, w, v, raw in wire.fields(item)}
            if fields.get(2) == name.encode():
                rows.append(fields[1])
    io.require(len(rows) == 1, 'Unique exact player class required')
    return rows[0]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidate', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    io.require(a.out.is_absolute() and a.out.is_relative_to(io.SCRATCH) and not a.out.exists(), 'Fresh report required')
    io.ordinary_path(a.out.parent, (io.SCRATCH,))
    br, bounds = io.document(io.ROOT/'DemoWriter/reports/build-transition-2000938-20261029/DICER-r22-full-source-boundaries-v1.json')
    source = bounds['source']; candidate = io.pin(a.candidate)
    io.require(io.pin(source['path']) == source, 'Exact original source required')
    demos = {'source': Path(source['path']), 'candidate': a.candidate}
    writer = io.ROOT/'DemoWriter/target/release/demo-writer.exe'
    reader = io.ROOT/'DemoWriter/target/release/audit-entity-fields.exe'
    tool_refs = [io.pin(x) for x in (writer, reader)]
    classes = {}; paths = {}
    for role, demo in demos.items():
        classes[role] = class_id(demo.read_bytes(), 'CCSPlayerPawn')
        raw = subprocess.check_output([str(writer), 'class-paths', '--class', 'CCSPlayerPawn', str(demo)], timeout=120).decode()
        table = {k: json.loads(v) for k, v in (line.split('\t', 1) for line in raw.splitlines())}
        paths[role] = {name: table['CCSPlayerPawn.'+name] for name in NAMES}
    packet_ticks = {f[2] for f in wire.frames(demos['source'].read_bytes()) if f[1] & ~64 == 7}
    mismatch = collections.Counter(); unknown = collections.Counter(); samples = 0; examples = []; segments = []
    with tempfile.TemporaryDirectory(prefix='external-state-', dir=io.SCRATCH) as temp:
        temp = Path(temp)
        seen = set()
        for seg in bounds['segments']:
            keys = sorted({(t, actor['pawn'], actor['wire'] >> 14)
                           for t in range(seg['first'], seg['last']+1) if t in packet_ticks
                           for actor in seg['actors']})
            # Boundary singleton segments deliberately repeat the next interval's
            # first packet. Compare each exact generation/tick once.
            keys = [key for key in keys if key not in seen]
            seen.update(keys)
            if not keys:
                continue
            results = {}
            for role, demo in demos.items():
                queries = [dict(tick=t, entity_id=e, class_id=classes[role], serial=s,
                                field_paths=[paths[role][n] for n in NAMES]) for t, e, s in keys]
                query = temp/(role+'.json'); query.write_text(json.dumps(dict(queries=queries)), encoding='utf8')
                raw = subprocess.check_output([str(reader), str(demo), str(query)], timeout=180)
                io.require(len(raw) < 48*1024**2, 'Bounded segment result required')
                rows = json.loads(raw); lookup = {}
                for r in rows:
                    key = (r['tick'], r['entity_id'], r['serial'], tuple(r['field_path']))
                    io.require(key not in lookup or lookup[key] == r['value'], 'Ambiguous resident field')
                    lookup[key] = r['value']
                io.require(len(lookup) == len(keys)*len(NAMES), 'Complete generation-specific field coverage required')
                results[role] = {(t,e,s,n): lookup[t,e,s,tuple(paths[role][n])] for t,e,s in keys for n in NAMES}
            count = 0
            for key, value in results['source'].items():
                other = results['candidate'][key]
                if not (value.startswith(KINDS[key[-1]]+'(') and other.startswith(KINDS[key[-1]]+'(')):
                    unknown[key[-1]] += 1
                if value != other:
                    mismatch[key[-1]] += 1; count += 1
                    if len(examples) < 20:
                        examples.append(dict(tick=key[0], pawn=key[1], serial=key[2], field=key[3], source=value, candidate=other))
            samples += len(keys)
            segments.append(dict(first=seg['first'], last=seg['last'], actor_ticks=len(keys), mismatches=count))
            print(json.dumps(segments[-1]), flush=True)
    io.require(samples == bounds['required_ordinary_alive_actor_cells'], 'Exact full required-alive coverage required')
    io.require(io.pin(source['path']) == source and io.pin(a.candidate) == candidate and
               all(io.pin(x['path']) == x for x in tool_refs), 'Inputs changed')
    report = dict(schema='external-player-state-audit.v1', producer=io.pin(__file__), source=source, candidate=candidate,
                  bounds=br, tools=tool_refs, class_ids=classes, actor_ticks=samples, fields_per_actor_tick=len(NAMES),
                  field_comparisons=samples*len(NAMES), mismatch_counts=dict(mismatch), unknown_counts=dict(unknown),
                  examples=examples, segments=segments, conversion_qualified=False,
                  limitations='Resident network fields on required alive ordinary packets only; no bones, rendered weapons, dead actors, skins or lighting qualification.')
    a.out.write_text(json.dumps(report, indent=2)+'\n', encoding='utf8')
    print(json.dumps(dict(report=io.pin(a.out), actor_ticks=samples, mismatches=sum(mismatch.values()))))
    return 0 if not mismatch and not unknown else 1


if __name__ == '__main__':
    raise SystemExit(main())
