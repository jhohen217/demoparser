"""Replay only the actual unparented scene-history quaternion channel.

Translation/Hermite, parents, attachment changes and setter hysteresis are not
reimplemented. This variable must never be replaced by the animation-pose ring.
"""
import math
import struct

from .native_qangle_blend_2000947_v1 import f32
from .current_capture_2000938 import destination_dockcase_v1 as io


def quaternion_blend(old, new, fraction, k):
    io.require(0 <= fraction <= 1 and len(old) == len(new) == 4, 'Bounded quaternion blend required')
    products = [f32(a*b) for a, b in zip(old, new)]
    dot = f32(f32(products[0]+products[1])+f32(products[2]+products[3]))
    absolute = abs(dot)
    t = f32(fraction)
    centered = f32(t-k['0x17401e9'])
    v5 = f32(k['0x17401d7']-f32(absolute*k['0x1740207']))
    v1 = f32(f32(absolute*k['0x174020f'])-k['0x1740222'])
    v5 = f32(f32(v5*absolute)-k['0x1740236'])
    v1 = f32(f32(v1*absolute)+k['0x174023e'])
    v5 = f32(f32(v5*absolute)+k['0x174024a'])
    v5 = f32(f32(v5*f32(centered*centered))+v1)
    cubic = f32(f32(centered*t)*f32(t-k['0x174025d']))
    weight = f32(f32(v5*cubic)+t)
    old_weight = f32(k['0x174025d']-weight)
    if dot <= 0:
        weight = -weight
    result = [f32(f32(a*old_weight)+f32(b*weight)) for a, b in zip(old, new)]
    squares = [f32(v*v) for v in result]
    norm = f32(math.sqrt(f32(f32(squares[0]+squares[1])+f32(squares[2]+squares[3]))))
    io.require(norm > 0, 'Degenerate scene rotation is unmodelled')
    return [f32(v/norm) for v in result]


def angles(q):
    x, y, z, w = q
    return [f32(math.degrees(v)) for v in (
        math.asin(max(-1., min(1., 2*(w*y-z*x)))),
        math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z)),
        math.atan2(2*(w*x+y*z), 1-2*(x*x+y*y)))]


def replay(scene, argument, constants):
    io.require(scene['mode'] == argument['phase'] and argument['delay_bypass_argument'] == 0,
               'Same observed native phase and delay argument required')
    target = f32(argument['requested_time']-scene['layout']['delay_seconds'])
    points = scene['entries']
    base = dict(effective_time=target, requested_time=argument['requested_time'], mode=scene['mode'])
    exact = next((p for p in points if p['seconds'] == target), None)
    pair = next(((old, new) for new, old in zip(points, points[1:])
                 if old['seconds'] < target < new['seconds']), None)
    selected = [exact] if exact else list(pair) if pair else []
    if not selected:
        return dict(base, classification='outside_scene_rotation_history')
    values = [bytes.fromhex(p['value_hex']) for p in selected]
    io.require(all(len(v) == 96 for v in values), 'Whole original scene snapshots required')
    if any(v[0x54] != 0 or struct.unpack_from('<I', v, 0x48)[0] != 0xffffffff for v in values):
        return dict(base, classification='parented_or_discontinuous_scene_rotation_unmodelled')
    if any(v[0x48:0x54] != values[0][0x48:0x54] for v in values):
        return dict(base, classification='scene_attachment_transition_unmodelled')
    quaternions = [list(struct.unpack_from('<4f', v, 0x10)) for v in values]
    alpha = 0. if exact else f32(f32(target-selected[0]['seconds'])/
                               f32(selected[1]['seconds']-selected[0]['seconds']))
    predicted = quaternions[0] if exact else quaternion_blend(*quaternions, alpha, constants)
    return dict(base, classification='exact_scene_rotation_endpoint' if exact else 'native_scene_rotation_blend',
        endpoints=[p['tick'] for p in selected], alpha=alpha, predicted_quaternion=predicted,
        predicted_hex=struct.pack('<4f', *predicted).hex(), predicted_angles=angles(predicted),
        full_transform_replayed=False, scene_setter_replayed=False)
