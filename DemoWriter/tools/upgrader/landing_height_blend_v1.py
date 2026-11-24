"""Author the standing in-air landing blend from source height samples.

The installed locomotion graph uses a height curve, a damped spring, a
height-sampled pose, and a half-speed playing clip. This evaluator covers the
flat-floor standing branch with those two samples.
"""
from dataclasses import dataclass
from math import isfinite, tau


def clamp(value, minimum, maximum):
    return min(maximum, max(minimum, value))


def raw_unit(value, maximum):
    return int(clamp(value, 0, 1) * maximum + 0.5)


@dataclass
class StandingLandingBlend:
    playing_clip_duration: float
    spring_value: float = 50.0
    spring_speed: float = 0.0
    playing_phase: float = 0.0

    def __post_init__(self):
        if not isfinite(self.playing_clip_duration) or self.playing_clip_duration <= 0:
            raise ValueError("The installed playing clip must have a finite positive duration")

    def advance(self, height):
        if not isfinite(height) or height < 0:
            raise ValueError("A finite nonnegative source height is required")
        interval = 1 / 64
        omega = tau * 5
        omega_step = omega * interval
        target = clamp((height - 10) * 50 / 30, 0, 50)
        self.spring_speed = (
            self.spring_speed + interval * omega * omega * (target - self.spring_value)
        ) / (1 + 2 * omega_step + omega_step * omega_step)
        self.spring_value += interval * self.spring_speed

        # The stationary pose branch has zero duration. The playing branch
        # contributes its duration in proportion to the current blend weight.
        weight = clamp((self.spring_value - 10) / 40, 0, 1)
        if weight > 0:
            self.playing_phase = min(1.0, self.playing_phase
                                     + interval / (2 * self.playing_clip_duration * weight))
        else:
            self.playing_phase = 1.0
        pose = (50 - height) / (50 - 5.8129496574401855)
        return {
            "height_pose": raw_unit(pose, 65535),
            "playing_phase": raw_unit(self.playing_phase, 65535),
            "playing_weight": raw_unit(weight, 255),
            "weighted": 0 < weight < 1,
        }
