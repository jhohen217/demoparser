"""Typed recorded inputs to the current pawn's Aim calculation.

These are packet-resident values, including baselines, not evaluated punch or
graph inputs at a native animation timestamp. In particular, a base angle is
not the time-dependent punch returned by the engine. Missing fields are errors;
explicit zeros remain zeros. This does not replace the frozen eye-only pilot.
"""
import json
import math
import re


FIELDS = {
    'eye': ('CCSPlayerPawn.m_angEyeAngles', 'QAngle'),
    'body': ('CCSPlayerPawn.CBodyComponentBaseAnimGraph.m_angRotation', 'QAngle'),
    'predictable_tick': ('CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseTick', 'GameTick_t'),
    'predictable_fraction': ('CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseTickInterpAmount', 'float32'),
    'predictable_angle': ('CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseAngle', 'QAngle'),
    'predictable_velocity': ('CCSPlayerPawn.CCSPlayer_AimPunchServices.m_predictableBaseAngleVel', 'QAngle'),
    'unpredictable_tick': ('CCSPlayerPawn.CCSPlayer_AimPunchServices.m_unpredictableBaseTick', 'GameTick_t'),
    'unpredictable_angle': ('CCSPlayerPawn.CCSPlayer_AimPunchServices.m_unpredictableBaseAngle', 'QAngle'),
    'view_angle': ('CCSPlayerPawn.CCSPlayer_CameraServices.m_vecCsViewPunchAngle', 'QAngle'),
    'view_tick': ('CCSPlayerPawn.CCSPlayer_CameraServices.m_nCsViewPunchAngleTick', 'GameTick_t'),
    'view_fraction': ('CCSPlayerPawn.CCSPlayer_CameraServices.m_flCsViewPunchAngleTickRatio', 'float32'),
}


def typed_value(row, schema):
    if row['schema_type'] != schema:
        raise ValueError('Exact network field type required: '+row['field_name'])
    text = row['value']
    if schema == 'QAngle':
        match = re.fullmatch(r'VecXYZ\((\[.*\])\)', text)
        if not match:
            raise ValueError('Typed three-component network angle required')
        value = json.loads(match[1])
        if type(value) is not list or len(value) != 3:
            raise ValueError('Three angle components required')
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in value):
            raise ValueError('Finite angle components required')
        return value
    if schema == 'GameTick_t':
        match = re.fullmatch(r'I32\((-?\d+)\)', text)
        if not match or not -(1 << 31) <= int(match[1]) < 1 << 31:
            raise ValueError('Typed signed32 game tick required')
        return int(match[1])
    if schema != 'float32':
        raise ValueError('Unsupported Aim input type')
    match = re.fullmatch(r'F32\(([^()]+)\)', text)
    if not match:
        raise ValueError('Typed float32 network fraction required')
    value = float(match[1])
    if not math.isfinite(value) or not 0 <= value < 1:
        raise ValueError('Finite network fraction in [0,1) required')
    return value


def recorded_inputs(rows, *, entity_id, class_id, serial, labels):
    """Read reconciled, complete resident snapshots of one exact pawn lifetime."""
    labels = list(labels)
    if not labels or len(set(labels)) != len(labels) or any(type(t) is not int for t in labels):
        raise ValueError('Unique explicit packet labels required')
    by_name = {name: (key, schema) for key, (name, schema) in FIELDS.items()}
    selected = {tick: {} for tick in labels}
    paths = {}
    seen = set()
    for row in rows:
        if (row['entity_id'], row['class_id'], row['serial']) != (entity_id, class_id, serial):
            raise ValueError('Mixed pawn lifetime in Aim inputs')
        if row['tick'] not in selected:
            raise ValueError('Unexpected packet label')
        path = tuple(row['field_path'])
        if not path or len(path) > 7 or any(type(n) is not int or n < 0 for n in path):
            raise ValueError('Exact bounded serializer path required')
        identity = (row['tick'], path)
        if identity in seen:
            raise ValueError('Duplicate resident field; reconcile checkpoints first')
        seen.add(identity)
        if row['field_name'] not in by_name:
            continue
        key, schema = by_name[row['field_name']]
        if key in selected[row['tick']] or key in paths and paths[key] != path:
            raise ValueError('Ambiguous or changing Aim field path')
        paths[key] = path
        selected[row['tick']][key] = dict(value=typed_value(row, schema),
            field_name=row['field_name'], field_path=list(path), schema_type=schema,
            raw_value=row['value'])
    for tick, fields in selected.items():
        missing = sorted(set(FIELDS)-fields.keys())
        if missing:
            raise ValueError(f'Missing resident Aim fields at {tick}: {missing}; unknown is not zero')
    return [dict(label=tick, fields=selected[tick],
                 evaluated_punch_at_animation_time_qualified=False)
            for tick in labels]
