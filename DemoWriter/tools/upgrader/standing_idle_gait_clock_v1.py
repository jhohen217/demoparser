"""Time the idle vertex of the standing movement blend."""
from dataclasses import dataclass
from math import isfinite

from .grounded_gait_phase_v1 import advance_phase


@dataclass
class StandingIdleGaitClock:
    idle_clip: str
    clip_seconds: float
    speed_multiplier: float
    target_seconds: float
    initialized: bool = False

    def __post_init__(self):
        if not self.idle_clip or any(not isfinite(value) or value <= 0
                                     for value in (self.clip_seconds,self.speed_multiplier,self.target_seconds)):
            raise ValueError("Standing idle gait needs positive finite installed durations and speed")

    @property
    def cold_seconds(self):
        return self.clip_seconds / self.speed_multiplier

    def duration(self):
        """Return the effective duration left by evaluating this vertex."""
        seconds = self.target_seconds if self.initialized else self.cold_seconds
        self.initialized = True
        return seconds

    def advance(self, phase, previous_weights, durations):
        """Advance inside the same Move state using its preceding weights."""
        if previous_weights.get(self.idle_clip,0) > 0:
            durations = {**durations,self.idle_clip:self.duration()}
        return advance_phase(phase,previous_weights,durations)


def blend_duration_interval(left, right, raw_weight):
    """Bound duration with one quantization half-step on either side of a blend."""
    if type(raw_weight) is not int or not 0 <= raw_weight <= 255:
        raise ValueError("Expected an eight-bit gait weight")
    low = max(0,(raw_weight-.5)/255)
    high = min(1,(raw_weight+.5)/255)
    return (
        min((1-w)*left[0]+w*right[0] for w in (low,high)),
        max((1-w)*left[1]+w*right[1] for w in (low,high)),
    )
