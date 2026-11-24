"""Select and time the standing rifle west-to-east planted turn."""
from dataclasses import dataclass
from math import isfinite, pi, sin

from .landing_height_blend_v1 import raw_unit


def west_to_east_clip(speed, phase, weights, events, *, slow_min=80, fast_min=170):
    if not isfinite(speed) or speed < 0 or not isfinite(phase) or not 0 <= phase < 1:
        raise ValueError("Finite standing velocity and normalized outgoing phase required")
    crossleg = any(weights.get(clip,0) > 0 and any(start <= phase < end for start,end in intervals)
                   for clip,intervals in events.items())
    if speed < slow_min:
        return "planted_start_e_rifle"
    prefix = "planted_slow" if speed <= fast_min else "planted"
    suffix = "_crossleg" if crossleg else ""
    return f"{prefix}_w2e{suffix}_rifle"


@dataclass(frozen=True)
class PlantTurnBlend:
    entry_seconds: float
    exit_seconds: float
    return_age: int

    def __post_init__(self):
        if (not isfinite(self.entry_seconds) or not 0 < self.entry_seconds < 1 or
                not isfinite(self.exit_seconds) or not 0 < self.exit_seconds < 1 or
                type(self.return_age) is not int or self.return_age < self.entry_seconds*64):
            raise ValueError("Expected the verified standing plant-to-gait timings")

    def at(self, age, clip_seconds):
        """Return the plant sample and either the entry or exit blend at one label."""
        if type(age) is not int or age < 0 or not isfinite(clip_seconds) or clip_seconds <= 0:
            raise ValueError("Positive clip duration and nonnegative plant age required")
        entry = (age+1)/(64*self.entry_seconds)
        outgoing = (age-self.return_age+1)/(64*self.exit_seconds)
        clip = raw_unit((age+1)/(64*clip_seconds),65535) if outgoing < 1 else None
        return dict(plant_clock=clip,
                    entry_weight=raw_unit(entry,255) if entry < 1 else None,
                    exit_weight=raw_unit(sin(outgoing*pi/2),255) if 0 < outgoing < 1 else None)
