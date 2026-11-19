"""Current recoil evaluator from explicit base states and evaluation timestamp.

No packet offset or observer timestamp is inferred here. This completes the
cache selection/extrapolation, native blend polynomial, clamp/cutoff and scale.
Standard trig is used; bit-exact native trigonometry is not claimed. The
separate source/clock binding must be qualified before generating recipes.
"""
import math

from .source_aim_values_v1 import f32
from .recoil_cache_values_2000947_v1 import cache_values, vector, length
from .native_qangle_blend_2000947_v1 import quaternion


COEFFICIENTS = dict(a=3.5564498901367188, b=1.435189962387085,
                    c=.21563799679279327, d=1.0602099895477295,
                    e=3.2451999187469482, f=.8480129837989807,
                    g=1.090399980545044)


def timestamp(value):
    if type(value) is not dict or set(value) != {'tick', 'fraction'}:
        raise ValueError('Explicit native tick/fraction pair required')
    tick, fraction = value['tick'], value['fraction']
    if type(tick) is not int or not -(1 << 31) <= tick < 1 << 31:
        raise ValueError('Signed32 native tick required')
    if type(fraction) not in (int, float) or not math.isfinite(fraction) or not 0 <= fraction < 1:
        raise ValueError('Normalized finite tick fraction required')
    fraction = f32(fraction)
    if fraction >= 1:
        raise ValueError('Fraction rounds outside normalized float32 range')
    return tick, fraction


def interpolate(old, new, fraction):
    """The evaluator always performs its quaternion path, including endpoints."""
    old, new = vector(old), vector(new)
    if type(fraction) not in (int, float) or not math.isfinite(fraction) or not 0 <= fraction <= 1:
        raise ValueError('Bounded interpolation fraction required')
    a = quaternion([max(-89., min(89., v)) for v in old])
    b = quaternion([max(-89., min(89., v)) for v in new])
    products = [f32(x*y) for x, y in zip(a, b, strict=True)]
    dot = f32(f32(products[0]+products[1])+f32(products[2]+products[3]))
    absolute, t, k = abs(dot), f32(fraction), COEFFICIENTS
    centered = f32(t-.5)
    v5 = f32(k['a']-f32(absolute*k['b']))
    v1 = f32(f32(absolute*k['c'])-k['d'])
    v5 = f32(f32(v5*absolute)-k['e'])
    v1 = f32(f32(v1*absolute)+k['f'])
    v5 = f32(f32(v5*absolute)+k['g'])
    v5 = f32(f32(v5*f32(centered*centered))+v1)
    cubic = f32(f32(t*centered)*f32(t-1))
    weight = f32(f32(v5*cubic)+t)
    old_weight = f32(1-weight)
    if dot <= 0:
        weight = -weight
    q = [f32(f32(x*old_weight)+f32(y*weight)) for x, y in zip(a, b, strict=True)]
    squares = [f32(v*v) for v in q]
    magnitude = f32(math.sqrt(f32(f32(squares[0]+squares[1])+f32(squares[2]+squares[3]))))
    if not magnitude:
        raise ValueError('Native zero-normalization fallback operand is not qualified')
    x, y, z, w = [f32(v/magnitude) for v in q]
    pitch = math.asin(max(-1., min(1., 2*(w*y-z*x))))
    yaw = math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z))
    roll = math.atan2(2*(w*x+y*z), 1-2*(x*x+y*y))
    return [f32(math.degrees(v)) for v in (pitch, yaw, roll)]


def evaluate(base_angle, base_velocity, base_time, evaluation_time, *, doubled):
    if type(doubled) is not bool:
        raise ValueError('Explicit native scale flag required')
    before_tick, before_fraction = timestamp(base_time)
    after_tick, after_fraction = timestamp(evaluation_time)
    ticks = after_tick-before_tick
    if not -(1 << 31) <= ticks < 1 << 31:
        raise ValueError('Native elapsed tick overflow refused')
    fraction = f32(after_fraction-before_fraction)
    if fraction < 0:
        fraction = f32(fraction+1)
        if fraction >= 1:
            fraction = 0.
        else:
            ticks -= 1
    elapsed_ticks = f32(f32(ticks)+fraction)
    seconds = f32(elapsed_ticks*.015625) if elapsed_ticks > 0 else 0.
    scaled = f32(seconds*128.)
    if scaled >= 1 << 30:
        raise ValueError('Bounded native recoil horizon required')
    index = math.trunc(scaled)
    phase = f32(scaled-f32(index))
    samples = cache_values(base_angle, base_velocity, min(index+2, 129))
    damping = f32(math.exp(-.0625))

    def sample(at):
        if at < len(samples):
            return samples[at]
        factor = f32(math.pow(damping, at-len(samples)+1))
        return [f32(value*factor) for value in samples[-1]]

    result = interpolate(sample(index), sample(index+1), phase)
    if length(result) < .03125:
        result = [0., 0., 0.]
    if doubled:
        result = [f32(v+v) for v in result]
    return dict(angle=result, sample_index=index, interpolation_fraction=phase,
                generated_cache_samples=len(samples), elapsed_seconds=seconds,
                bit_exact_native_trig_claimed=False)


def service(predictable, unpredictable, evaluation_time, *, doubled):
    """Both service branches use the same explicit evaluation clock and flag."""
    first = evaluate(predictable['angle'], predictable['velocity'], predictable['time'], evaluation_time, doubled=doubled)
    second = evaluate(unpredictable['angle'], [0., 0., 0.], unpredictable['time'], evaluation_time, doubled=doubled)
    return dict(angle=[f32(a+b) for a, b in zip(first['angle'], second['angle'], strict=True)],
                predictable=first, unpredictable=second,
                source_clock_binding_qualified=False, graph_pose_accuracy_qualified=False)
