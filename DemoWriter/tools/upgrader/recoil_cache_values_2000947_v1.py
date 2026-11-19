"""Reconstruct the current evaluator's cached 128-Hz recoil samples.

This is the integration cache, not the final quaternion-interpolated punch.
The caller supplies the actual cache base angle/velocity and requested count.
It does not infer native evaluation time from demo labels or add recoil to Aim.
Python's exp may differ from tier0's V_expf; native comparisons retain that
numeric error instead of promising bit-exact transcendental functions.
"""
import math

from .source_aim_values_v1 import f32


def vector(value):
    if type(value) not in (list, tuple) or len(value) != 3:
        raise ValueError('Three-component recoil vector required')
    if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1000000 for v in value):
        raise ValueError('Bounded finite recoil components required')
    return [f32(v) for v in value]


def length(value):
    squares = [f32(v*v) for v in value]
    return f32(math.sqrt(f32(f32(squares[0]+squares[1])+squares[2])))


def cache_values(base_angle, base_velocity, count):
    if type(count) is not int or not 1 <= count <= 129:
        raise ValueError('Actual bounded nonempty native cache count required')
    angle, velocity = vector(base_angle), vector(base_velocity)
    result = [list(angle)]
    damping = f32(math.exp(-.0625))
    for step in range(1, count):
        angle = [f32(v*damping) for v in angle]
        magnitude = length(angle)
        if magnitude > .140625:
            factor = f32(1-f32(.140625/magnitude))
            angle = [f32(v*factor) for v in angle]
        else:
            angle = [0., 0., 0.]
        for endpoint in (step-1, step):
            elapsed = f32(endpoint*.0078125)
            decay = f32(math.exp(f32(elapsed*-4.5)))
            v = [f32(component*decay) for component in velocity]
            if length(v) < .03125:
                v = [0., 0., 0.]
            increment = [f32(component*.00390625) for component in v]
            angle = [f32(a+b) for a, b in zip(angle, increment, strict=True)]
        result.append(list(angle))
    return result
