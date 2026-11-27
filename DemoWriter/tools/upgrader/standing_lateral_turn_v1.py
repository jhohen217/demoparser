"""Select and time the standing rifle west-to-east planted turn."""
from dataclasses import dataclass
from math import isfinite, pi, sin

from .landing_height_blend_v1 import raw_unit


def west_to_east_clip(speed, phase, weights, events, *, slow_min=80, fast_min=170):
    return lateral_turn_clip("w2e",speed,phase,weights,events,slow_min=slow_min,fast_min=fast_min)


def lateral_turn_clip(side, speed, phase, weights, events, *, slow_min=80, fast_min=170):
    if side not in ("w2e","e2w"):
        raise ValueError("Expected an opposed east/west turn")
    if not isfinite(speed) or speed < 0 or not isfinite(phase) or not 0 <= phase < 1:
        raise ValueError("Finite standing velocity and normalized outgoing phase required")
    crossleg = any(weights.get(clip,0) > 0 and any(start <= phase < end for start,end in intervals)
                   for clip,intervals in events.items())
    if speed < slow_min:
        return "planted_start_e_rifle" if side == "w2e" else "planted_start_w_rifle"
    prefix = "planted_slow" if speed <= fast_min else "planted"
    suffix = "_crossleg" if crossleg else ""
    return f"{prefix}_{side}{suffix}_rifle"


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

    def at(self, age, clip_seconds, *, exit_easing="OutSine"):
        """Return the plant sample and either the entry or exit blend at one label."""
        if type(age) is not int or age < 0 or not isfinite(clip_seconds) or clip_seconds <= 0:
            raise ValueError("Positive clip duration and nonnegative plant age required")
        entry = (age+1)/(64*self.entry_seconds)
        outgoing = (age-self.return_age+1)/(64*self.exit_seconds)
        clip = raw_unit((age+1)/(64*clip_seconds),65535) if outgoing < 1 else None
        if exit_easing == "OutSine":
            fade = sin(outgoing*pi/2)
        elif exit_easing == "OutQuint":
            fade = 1-(1-outgoing)**5
        else:
            raise ValueError("Expected a verified plant exit easing")
        return dict(plant_clock=clip,
                    entry_weight=raw_unit(entry,255) if entry < 1 else None,
                    exit_weight=raw_unit(fade,255) if 0 < outgoing < 1 else None)

    def interrupted_exit(self, delay, counter_age, duration):
        """Continue an interrupted exit with one cache write and the remaining reads."""
        if type(delay) is not int or delay < self.return_age or type(counter_age) is not int or counter_age < 0:
            raise ValueError("Counter-turn must begin during or after the prior plant exit")
        old = self.at(delay+counter_age,duration)
        if old["exit_weight"] is None or self.at(counter_age,duration)["entry_weight"] is None:
            return None
        return dict(weight=old["exit_weight"],
                    plant_clock=old["plant_clock"] if counter_age == 0 else None)
