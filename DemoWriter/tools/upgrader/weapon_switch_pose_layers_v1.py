"""Construct the standing SSG 08, default T knife and HE switch layers."""

from dataclasses import dataclass

from .landing_height_blend_v1 import raw_unit


RIFLE_IDLE = "animation/anims/world/rifle/rifle_ssg08/idle_ssg08.vnmclip_c"
RIFLE_DRAW = "animation/anims/world/rifle/rifle_ssg08/draw_ssg08.vnmclip_c"
RIFLE_SHOT = "animation/anims/world/rifle/rifle_ssg08/shoot_ssg08.vnmclip_c"
KNIFE_IDLE = "animation/anims/world/knife/default_t/idle_default_t.vnmclip_c"
KNIFE_DRAW = "animation/anims/world/knife/default_t/draw_default_t.vnmclip_c"
HE_IDLE = "animation/anims/world/grenade/_default_grenade/idle_grenade.vnmclip_c"
HE_DRAW = "animation/anims/world/grenade/_default_grenade/draw_grenade.vnmclip_c"


@dataclass(frozen=True)
class Clip:
    resource: str
    phase: int


@dataclass(frozen=True)
class Blend:
    kind: int
    left: object
    right: object
    weight: int
    # None means no mask. An empty tuple means one reference to the named upper mask.
    mask_fades: tuple[int, ...] | None = None


def blend_payload(weight, mask_fades, mask_bits):
    """Return typed fields for a blend and a left-associative upper mask tree."""
    fields = [("blend.weight_raw8", weight, 8), ("blend.has_mask", int(mask_fades is not None), 1)]
    if mask_fades is None:
        return fields
    count = 1 + 2 * len(mask_fades)
    width = count.bit_length()
    fields.extend((("mask.count", count, 5), ("mask.op0.kind", 0, 3),
                   ("mask.op0.named_index", 0, mask_bits)))
    for index, weight in enumerate(mask_fades):
        sample = 2 * index + 1
        fields.extend(((f"mask.op{sample}.kind", 0, 3),
                       (f"mask.op{sample}.named_index", 0, mask_bits),
                       (f"mask.op{sample+1}.kind", 2, 3),
                       (f"mask.op{sample+1}.operand0", sample-1, width),
                       (f"mask.op{sample+1}.operand1", sample, width),
                       (f"mask.op{sample+1}.weight_raw8", weight, 8)))
    return fields


def phase(age, seconds):
    return raw_unit((age + 1) / (64 * seconds), 65535)


def ramp(age, seconds):
    return raw_unit((age + 1) / (64 * seconds), 255)


def idle_crossfade(left, masks, right, age):
    weight = ramp(age, .2)
    if weight == 255:
        return right, ()
    return Blend(7, left, right, weight), (*masks, weight)


def transition_layers(tick, *, shot, knife, rifle, he, shot_seconds):
    """Carry the outgoing actions independently of the original held handle."""
    if not shot < knife <= tick or not 0 < rifle-knife <= 6 or he <= knife+12:
        raise ValueError("Expected a short knife interruption before the original rifle and HE equips")
    age = tick - knife
    knife_idle, rifle_idle = Clip(KNIFE_IDLE, 0), Clip(RIFLE_IDLE, 0)
    if age < 12:
        idle, idle_masks = idle_crossfade(rifle_idle, (), knife_idle, age)
    else:
        idle, idle_masks = idle_crossfade(knife_idle, (), rifle_idle, age-12)
    if tick >= he:
        idle, idle_masks = idle_crossfade(idle, idle_masks, Clip(HE_IDLE, 0), tick-he)
    upper = Blend(8, None, idle, 255, idle_masks)

    knife_draw = Clip(KNIFE_DRAW, phase(age, 1))
    if age < 6:
        weight = ramp(age, .1)
        draw = Blend(10, upper, knife_draw, weight, (weight,))
    else:
        rifle_draw = Clip(RIFLE_DRAW, phase(age-6, 1))
        if age < 12:
            weight = ramp(age-6, .1)
            draw = Blend(10, upper, Blend(7, knife_draw, rifle_draw, weight), 255, (weight,))
        elif tick < he:
            draw = Blend(10, upper, rifle_draw, 255, ())
        else:
            grenade = Clip(HE_DRAW, phase(tick-he, 1))
            if tick < he+6:
                weight = ramp(tick-he, .1)
                # The grenade variation evaluates the same clip in both input slots.
                incoming = Blend(7, grenade, grenade, weight)
                grenade = Blend(7, rifle_draw, incoming, weight)
                draw = Blend(10, upper, grenade, 255, (weight,))
            else:
                draw = Blend(10, upper, grenade, 255, ())
    recoil_weight = raw_unit(1 - (age+1)/(64*.2), 255)
    if recoil_weight:
        return Blend(8, draw, Clip(RIFLE_SHOT, phase(tick-shot, shot_seconds)), recoil_weight, ())
    return draw
