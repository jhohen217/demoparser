"""Grounded plant and landing layers for the standing knife-to-SSG 08 draw."""

from dataclasses import dataclass
from math import isfinite

from .landing_height_blend_v1 import clamp, raw_unit


@dataclass(frozen=True)
class GroundedLanding:
    plant: str | None
    plant_clock: int | None
    gait_weight: int | None
    knife_additive_clock: int | None
    rifle_additive_clock: int | None
    rifle_additive_weight: int | None
    draw_clock: int | None


def grounded_landing(age, draw_age, *, plant_duration, knife_duration, rifle_duration):
    """Build the contact-dependent clocks without selecting gait or aim.

    Age is zero on ground contact. Draw age is one on the weapon-select
    packet. This branch was observed with the weapon selected in flight.
    """
    if (type(age) is not int or type(draw_age) is not int or age < 0 or not 38 <= draw_age - age <= 58
            or any(not isfinite(value) or value <= 0
                   for value in (plant_duration, knife_duration, rifle_duration))):
        raise ValueError("Expected positive clip durations and standing contact in the observed draw age range")

    draw_age_at_contact = draw_age - age
    deploy_category_age = 58
    contact_on_rifle = draw_age_at_contact >= deploy_category_age
    fade_age = draw_age - deploy_category_age + 1
    in_additive_fade = not contact_on_rifle and 1 <= fade_age < 13
    use_knife_additive = not contact_on_rifle and fade_age < 13
    rifle_age = age if contact_on_rifle else fade_age
    use_rifle_additive = (contact_on_rifle or fade_age >= 1) and rifle_age < 64 * rifle_duration
    plant_live = age < 19 and (contact_on_rifle or fade_age <= 0)

    def clock(ticks, duration):
        return raw_unit(ticks / (64 * duration), 65535)

    # The move state blends in with quadratic ease-out over 0.2 seconds.
    plant_exit = clamp((age - 6) / (64 * .2), 0, 1)
    gait_weight = raw_unit(1 - (1 - plant_exit) ** 2, 255)
    return GroundedLanding(
        plant=("planted_start_n_rifle" if contact_on_rifle else "planted_start_n") if plant_live else None,
        plant_clock=clock(age + 1, plant_duration) if plant_live else None,
        gait_weight=gait_weight if plant_live else None,
        knife_additive_clock=clock(age, knife_duration) if use_knife_additive else None,
        rifle_additive_clock=clock(rifle_age, rifle_duration) if use_rifle_additive else None,
        rifle_additive_weight=raw_unit(fade_age / (64 * .2), 255) if in_additive_fade else None,
        draw_clock=raw_unit(draw_age / 64, 65535) if draw_age < 70 else None,
    )
