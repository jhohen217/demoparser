"""Replay the bound native two-snapshot CTransform interpolation operation.

Uses observed mode/time and delay, never a fitted label offset. Branches not
covered by retained transform buffers remain explicit. No seam limits apply.
"""
import math
import struct

from .current_capture_2000938 import destination_dockcase_v1 as io


def f32(v):
    return struct.unpack('<f', struct.pack('<f', v))[0]


def dot(a, b):
    p = [f32(x*y) for x,y in zip(a,b)]
    return f32(f32(p[0]+p[1])+f32(p[2]+p[3]))


def transform(a, b, alpha):
    if alpha == 0:
        return a
    if alpha == 1:
        return b
    translation = [f32(x+f32(f32(y-x)*alpha)) for x,y in zip(a[:4], b[:4])]
    sign = -1 if struct.pack('<f', dot(a[4:],b[4:]))[3] & 128 else 1
    q = [f32(f32(f32(1-alpha)*x)+f32(alpha*f32(y*sign))) for x,y in zip(a[4:], b[4:])]
    length = f32(math.sqrt(dot(q,q)))
    io.require(length > 0, 'Degenerate native quaternion branch is not covered')
    return (*translation, *(f32(v/length) for v in q))


def replay(history):
    argument = history.get('call_argument_observation')
    if argument is None:
        return dict(classification='native_call_arguments_not_observed')
    io.require(argument['profile']['sha256'] == '3E8FACA3C6070F9DD8586602D0831B0E09B860A13CC0EF09301C71BB68951CC5' and
               history['interpolation_mode_observed'] and argument['delay_bypass_argument'] == 0,
               'Exact native interpolation arguments required')
    contexts = [c for c in history['histories'] if c['mode'] == argument['phase']]
    io.require(len(contexts) == 1, 'Observed native mode requires one actual context')
    context, = contexts
    target = f32(argument['requested_time']-context['layout']['delay_seconds'])
    observed = [p for p in context['entries'] if p['snapshot']['available']]
    base = dict(phase=argument['phase'], requested_time=argument['requested_time'], effective_time=target,
                delay_seconds=context['layout']['delay_seconds'])
    for p in observed:
        if p['tick']/64 == target:
            return dict(base, classification='exact_history_endpoint', endpoints=[p['tick']], alpha=0.,
                        predicted_hex=p['snapshot']['transforms_hex'])
    pair = next(((old,new) for new,old in zip(observed,observed[1:]) if old['tick']/64 < target < new['tick']/64), None)
    if pair is None:
        return dict(base, classification='outside_observed_transform_bracket')
    old, new = pair
    if bytes.fromhex(old['value_hex'])[0x30] != bytes.fromhex(new['value_hex'])[0x30]:
        return dict(base, classification='snapshot_epoch_transition_unmodelled')
    alpha = f32(f32(target-old['tick']/64)/f32((new['tick']-old['tick'])/64))
    a, b = bytes.fromhex(old['snapshot']['transforms_hex']), bytes.fromhex(new['snapshot']['transforms_hex'])
    io.require(len(a) == len(b) == history['bone_count']*32, 'Whole matched model poses required')
    predicted = b''.join(struct.pack('<8f', *transform(x,y,alpha))
                        for x,y in zip(struct.iter_unpack('<8f',a),struct.iter_unpack('<8f',b)))
    return dict(base, classification='native_two_snapshot_blend', endpoints=[old['tick'],new['tick']], alpha=alpha,
                predicted_hex=predicted.hex())
