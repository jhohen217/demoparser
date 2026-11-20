"""Reconcile the separate legacy Nuke shot and cooldown clocks for intent selection."""

import math
import mmap
from pathlib import Path

from .build_viewmodel_draw_timing_v1 import f32
from .external_cs2_upgrader_v1 import payload, wire


def qualified_source(path):
    with Path(path).open('rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        header = next((payload(frame) for frame in wire.frames(data) if frame[1] & ~64 == 1), b'')
    fields = {number: value for number, _, value, _ in wire.fields(header)}
    return (fields.get(2), fields.get(5), fields.get(13)) == (14055, b'de_nuke', 10231)


def reconciled_primary_fields(fields, *, interval):
    """Return classification operands and evidence. Keep the recorded shot time."""
    if interval != 1/64:
        return fields, None
    shot = fields.get('m_fLastShotTime')
    if type(shot) not in (int, float) or not math.isfinite(shot) or shot <= 0:
        return fields, None
    shot = f32(shot)
    ends = []
    for side in ('Primary', 'Secondary'):
        tick = fields.get('m_nNext' + side + 'AttackTick')
        ratio = fields.get('m_flNext' + side + 'AttackTickRatio')
        if type(tick) is not int or type(ratio) not in (int, float) or not 0 <= ratio < 1:
            return fields, None
        ends.append(tick + f32(ratio))
    # Require two agreeing deadlines. Allow at most 1/64 of a legacy tick
    # between the independently observed shot time and the nominal duration.
    if abs(ends[0] - ends[1]) > 1e-4:
        return fields, None
    duration = ends[0]*interval - shot
    nominal = min((.4, .5), key=lambda value: abs(value - duration))
    error = max(abs(end*interval - shot - nominal) for end in ends)
    original_tolerance = max(1e-5, math.ldexp(1, math.frexp(shot)[1] - 24)*1.1)
    if abs(duration - nominal) < original_tolerance or error > interval/64:
        return fields, None
    aligned = (shot + nominal)/interval
    whole = math.floor(aligned)
    classification = dict(fields, m_nNextPrimaryAttackTick=whole, m_nNextSecondaryAttackTick=whole,
                          m_flNextPrimaryAttackTickRatio=aligned-whole,
                          m_flNextSecondaryAttackTickRatio=aligned-whole)
    return classification, dict(recorded_duration=duration, nominal_duration=nominal,
                                deadlines=ends, shot_time=shot, maximum_error=error)
