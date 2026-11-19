"""Current blend polynomial with float32 arithmetic and standard Euler maps.

The native trig implementations are not reproduced bit-for-bit; callers retain
numeric errors. Every blend coefficient comes from the pinned code profile.
"""
import math
import struct


def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]


def quaternion(angles):
    p, y, r = [math.radians(a)*.5 for a in angles]
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    return [f32(sr*cp*cy-cr*sp*sy), f32(cr*sp*cy+sr*cp*sy),
            f32(cr*cp*sy-sr*sp*cy), f32(cr*cp*cy+sr*sp*sy)]


def blend(old, new, fraction, constants):
    if not 0 <= fraction <= 1 or len(old) != 3 or len(new) != 3:
        raise ValueError('Bounded native interpolation interval required')
    if fraction == 0 or old == new:
        return list(old)
    if fraction == 1:
        return list(new)
    a, b = quaternion(old), quaternion(new)
    products = [f32(x*y) for x, y in zip(a, b)]
    dot = f32(f32(products[0]+products[1])+f32(products[2]+products[3]))
    absolute = abs(dot)
    k = constants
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
    q = [f32(f32(x*old_weight)+f32(y*weight)) for x, y in zip(a, b)]
    squares = [f32(x*x) for x in q]
    norm = f32(math.sqrt(f32(f32(squares[0]+squares[1])+f32(squares[2]+squares[3]))))
    x, y, z, w = [f32(v/norm) for v in q]
    pitch = math.asin(max(-1., min(1., 2*(w*y-z*x))))
    yaw = math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z))
    roll = math.atan2(2*(w*x+y*z), 1-2*(x*x+y*y))
    return [f32(math.degrees(v)) for v in (pitch, yaw, roll)]
