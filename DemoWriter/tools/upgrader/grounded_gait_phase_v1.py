"""Advance the standing gait cycle using the preceding blend's clip durations."""

from math import floor, isclose, isfinite

from .landing_height_blend_v1 import raw_unit


DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
SERVER_INTERVAL = 1 / 64


def direction_id(relative_degrees):
    """Classify movement in the body frame, with negative yaw toward NE."""
    if not isfinite(relative_degrees):
        raise ValueError("Finite body-relative movement direction required")
    return DIRECTIONS[floor((-relative_degrees % 360 + 22.5) / 45) % 8]


def entry_phase(relative_degrees, offsets):
    """Read the installed directional entry offset and its packed value."""
    direction = direction_id(relative_degrees)
    value = offsets[direction]
    if not isfinite(value) or not 0 <= value < 1:
        raise ValueError("Installed gait offset outside the normalized cycle")
    return direction, value, raw_unit(value, 65535)


def cycle_advance(weights, durations):
    """Measure one update using the last evaluated standing gait blend."""
    if (not weights or not isclose(sum(weights.values()), 1.0, abs_tol=1e-9)
            or any(not isfinite(weight) or weight < 0 for weight in weights.values())):
        raise ValueError("Expected finite normalized gait weights")
    duration = 0.0
    for clip, weight in weights.items():
        clip_duration = durations[clip]
        if not isfinite(clip_duration) or clip_duration <= 0:
            raise ValueError("Expected finite positive gait clip duration")
        duration += weight * clip_duration
    return SERVER_INTERVAL / duration


def advance_phase(phase, weights, durations):
    if not isfinite(phase) or not 0 <= phase < 1:
        raise ValueError("Gait phase outside the normalized cycle")
    return (phase + cycle_advance(weights, durations)) % 1.0
