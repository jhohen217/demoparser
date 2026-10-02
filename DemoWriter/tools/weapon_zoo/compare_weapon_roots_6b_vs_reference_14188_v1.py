"""Compare five absolute post-render named weapon-root matrices: 6B candidate vs genuine reference.

Inputs are the candidate weapons-only run receipt (measurements of schema
named-weapon-roots-only-post-render-group.14188.v1, written by
run_systemic_body_weapon_roots_14188_v1.py) and the retained reference receipt
(named-weapon-attachment-run.14188.v19, pawn 165 at public 6988). The paired body
check already showed both bodies at identical world positions for all 94 bones, so the
absolute world 3x4 roots are compared directly with no fitting or normalization.

Per carried item (9 AWP, 42 knife, 43 flash, 45 smoke, 61 USP): translation distance,
rotation Frobenius error and rotation angle, candidate vs reference, plus the repeat-to-repeat
spread inside each side. This is a measurement report only: no attachment, visibility or
physical acceptance is claimed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

ITEMS = (9, 42, 43, 45, 61)
CANDIDATE_GROUP_SCHEMA = 'named-weapon-roots-only-post-render-group.14188.v1'
REFERENCE_SCHEMA = 'named-weapon-attachment-run.14188.v19'


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest().upper()


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def split(m):
    require(len(m) == 12 and all(isinstance(x, (int, float)) and math.isfinite(x) for x in m),
            'root_world_3x4 must be 12 finite numbers')
    rot = [[m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]]
    return rot, (m[3], m[7], m[11])


def angle(ra, rb):
    """Rotation angle in degrees of R = ra^T rb, via atan2 (well conditioned near 0, unlike acos)."""
    r = [[sum(ra[k][i] * rb[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    s = math.sqrt((r[2][1] - r[1][2]) ** 2 + (r[0][2] - r[2][0]) ** 2 + (r[1][0] - r[0][1]) ** 2) / 2.0
    c = (r[0][0] + r[1][1] + r[2][2] - 1.0) / 2.0
    return math.degrees(math.atan2(s, c))


def delta(a, b):
    ra, ta = split(a); rb, tb = split(b)
    return {'translation': math.dist(ta, tb),
            'rotation_frobenius': math.sqrt(sum((ra[i][j] - rb[i][j]) ** 2 for i in range(3) for j in range(3))),
            'rotation_angle_deg': angle(ra, rb)}


def rows(measurement):
    out = {}
    for w in measurement['weapons']:
        item = w['econ_identity']['item_definition_index']
        require(item in ITEMS and item not in out, 'Unexpected or duplicate carried item')
        require(w.get('named_root') == 'weapon', 'Root is not the named weapon bone')
        out[item] = {'root': w['root_world_3x4'], 'active': bool(w['active']), 'model': w['model']}
    require(set(out) == set(ITEMS), 'Measurement lacks the exact five carried items')
    return out


def side(measurements, label):
    require(len(measurements) >= 1, label + ' has no measurement groups')
    groups = [rows(m) for m in measurements]
    roles = {i: {g[i]['active'] for g in groups} for i in ITEMS}
    require(roles[42] == {True} and all(roles[i] == {False} for i in ITEMS if i != 42),
            label + ' active/stowed roles differ from active knife and four stowed items')
    spread = {}
    for i in ITEMS:
        ds = [delta(groups[0][i]['root'], g[i]['root']) for g in groups[1:]]
        spread[i] = max((d['translation'] for d in ds), default=0.0)
    return groups, spread


def compare(candidate_receipt: dict, reference_receipt: dict) -> dict:
    cand = [m for m in candidate_receipt.get('measurements', []) if m.get('schema') == CANDIDATE_GROUP_SCHEMA]
    require(cand, 'Candidate receipt has no weapons-only root groups')
    require(reference_receipt.get('schema') == REFERENCE_SCHEMA, 'Unexpected reference receipt schema')
    ref = reference_receipt['measurements']
    cg, cspread = side(cand, 'candidate'); rg, rspread = side(ref, 'reference')
    per_item = {}
    for i in ITEMS:
        require(cg[0][i]['model'] == rg[0][i]['model'], f'Item {i} model differs')
        d = delta(rg[0][i]['root'], cg[0][i]['root'])
        per_item[str(i)] = {**d, 'active': cg[0][i]['active'], 'model': cg[0][i]['model'],
                            'candidate_repeat_spread_translation': cspread[i],
                            'reference_repeat_spread_translation': rspread[i]}
    return {'schema': 'weapon-roots-6b-vs-reference-comparison.14188.v1',
            'candidate_groups': len(cg), 'reference_groups': len(rg), 'per_item': per_item,
            'max_translation': max(v['translation'] for v in per_item.values()),
            'max_rotation_angle_deg': max(v['rotation_angle_deg'] for v in per_item.values()),
            'scope': 'Absolute post-render named weapon-root matrices only, first group each side; repeat spreads reported.',
            'attachment_acceptance': False, 'GPU_visibility': 'unproven', 'acceptance': False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--candidate-receipt', type=Path, required=True)
    ap.add_argument('--reference-receipt', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    require(not a.out.exists(), 'Refusing to overwrite comparison output')
    result = compare(json.loads(a.candidate_receipt.read_text(encoding='utf-8-sig')),
                     json.loads(a.reference_receipt.read_text(encoding='utf-8-sig')))
    result['inputs'] = {'candidate_receipt': {'path': str(a.candidate_receipt.resolve()), 'sha256': sha(a.candidate_receipt)},
                        'reference_receipt': {'path': str(a.reference_receipt.resolve()), 'sha256': sha(a.reference_receipt)}}
    with a.out.open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({k: result[k] for k in ('max_translation', 'max_rotation_angle_deg', 'acceptance')}))


if __name__ == '__main__':
    main()
