"""Measure the indirect-lighting toggle at a paused in-eye view in RAM."""

import re

import numpy as np

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .owned_frame_time_2000943_v1 import exchange
from .owned_window_pixels_v1 import HEIGHT, WIDTH, read_window
from .readonly_viewmodel_window_2000948_v1 import difference, rgb


THRESHOLD = 8


def layer_mask(visible, hidden, repeated):
    return ((difference(visible, repeated) <= THRESHOLD)
            & (np.minimum(difference(visible, hidden), difference(repeated, hidden)) > THRESHOLD))


def regional_change(enabled, disabled, mask):
    a = enabled[mask]
    b = disabled[mask]
    if len(a) == 0:
        return dict(pixels=0)
    signed = a.astype(np.int16) - b.astype(np.int16)
    return dict(pixels=len(a),
                changed=int((np.abs(signed).max(axis=1) > THRESHOLD).sum()),
                enabled_mean_rgb=a.mean(axis=0).tolist(), disabled_mean_rgb=b.mean(axis=0).tolist(),
                enabled_near_black=float((a.max(axis=1) < THRESHOLD).mean()),
                disabled_near_black=float((b.max(axis=1) < THRESHOLD).mean()),
                mean_signed_rgb=signed.mean(axis=0).tolist())


def measure_indirect(enabled, disabled, restored):
    on, off, on_repeat = enabled
    dark_on, dark_off, dark_on_repeat = disabled
    after_on, after_off, after_on_repeat = restored
    visible_with_light = layer_mask(on, off, on_repeat)
    visible_without_light = layer_mask(dark_on, dark_off, dark_on_repeat)
    visible_after_restore = layer_mask(after_on, after_off, after_on_repeat)
    image_restored = (difference(on, after_on) <= THRESHOLD) & (difference(off, after_off) <= THRESHOLD)
    layer = visible_with_light & visible_without_light & visible_after_restore & image_restored
    # Mask the outer HUD bands. A stable background pixel must be unaffected
    # by displaying the viewmodel in each of the three lighting passes.
    scene = ((difference(on, off) <= THRESHOLD)
             & (difference(dark_on, dark_off) <= THRESHOLD)
             & (difference(after_on, after_off) <= THRESHOLD)
             & (difference(after_on, after_on_repeat) <= THRESHOLD) & image_restored)
    scene[:70] = False
    scene[-50:] = False
    scene[:, :60] = False
    scene[:, -60:] = False
    return dict(viewmodel_pixels_with_indirect=int(visible_with_light.sum()),
                viewmodel_pixels_without_indirect=int(visible_without_light.sum()),
                restored_viewmodel_pixels=int(visible_after_restore.sum()),
                baseline_repeat_pixels=int((difference(on, on_repeat) > THRESHOLD).sum()),
                restored_repeat_pixels=int((difference(on, after_on) > THRESHOLD).sum()),
                stable_viewmodel=regional_change(on, dark_on, layer),
                stable_background=regional_change(off, dark_off, scene))


def paused_indirect(process, send, read, tick):
    def query(name):
        reply = exchange(send, read, [name])
        values = re.findall(r'(?m)^\s*'+name+r'\s*=\s*(true|false|[01])\s*$', reply)
        io.require(len(values) == 1, 'One boolean console readback required for '+name+': '+reply[-260:])
        return values[0] in ('true', '1')

    def set_control(name, value):
        exchange(send, read, [name+' '+str(int(value))])
        io.require(query(name) == value, 'Owned client refused '+name)
        read(.35)

    def frames():
        visible = rgb(read_window(process))
        set_control('r_drawviewmodel', False)
        hidden = rgb(read_window(process))
        set_control('r_drawviewmodel', True)
        repeat = rgb(read_window(process))
        io.require(min(int(visible.max()), int(hidden.max()), int(repeat.max())) >= 32,
                   'Each in-memory surface needs visible nonblank content')
        return visible, hidden, repeat

    original = {name: query(name) for name in ('r_drawviewmodel', 'r_indirectlighting')}
    io.require(all(original.values()), 'Normal enabled lighting and viewmodel controls required')
    try:
        enabled = frames()
        set_control('r_indirectlighting', False)
        disabled = frames()
        set_control('r_indirectlighting', True)
        restored = frames()
    finally:
        for name, value in original.items():
            if query(name) != value:
                set_control(name, value)
    return dict(tick=tick, width=WIDTH, height=HEIGHT, frames_saved=0, memory_reads=9,
                controls_restored=True, change_threshold=THRESHOLD,
                **measure_indirect(enabled, disabled, restored))
