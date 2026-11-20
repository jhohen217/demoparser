"""Measure in-eye rendering with a visibility change at a single frozen label."""

import re

import numpy as np

from ..current_capture_2000938 import destination_dockcase_v1 as io
from .owned_frame_time_2000943_v1 import exchange
from .owned_window_pixels_v1 import HEIGHT, WIDTH, read_window


def rgb(payload):
    return np.frombuffer(payload, dtype=np.uint8).reshape(HEIGHT, WIDTH, 4)[..., 2::-1]


def difference(a, b):
    return np.max(np.abs(a.astype(np.int16) - b.astype(np.int16)), axis=2)


def measure(on, off, restored):
    # The two enabled presentations provide a temporal-noise control at the same camera.
    noise = difference(on, restored)
    changed = np.minimum(difference(on, off), difference(restored, off))
    mask = changed > np.maximum(noise, 8)
    rows, columns = np.nonzero(mask)
    pixels = on[mask]
    return dict(repeat_changed_gt8=int((noise > 8).sum()), toggle_changed_gt8=int(pixels.shape[0]),
                enabled_max_channel=int(on.max()), disabled_max_channel=int(off.max()),
                bounds=[int(columns.min()), int(rows.min()), int(columns.max()+1), int(rows.max()+1)]
                if len(rows) else None,
                enabled_mean_rgb=pixels.mean(axis=0).tolist() if len(rows) else None,
                enabled_near_black_fraction=float((pixels.max(axis=1) < 8).mean()) if len(rows) else None)


def paused_viewmodel(process, send, read, tick):
    def query():
        reply = exchange(send, read, ['r_drawviewmodel'])
        values = re.findall(r'(?m)^\s*r_drawviewmodel\s*=\s*(true|false|[01])\s*$', reply)
        io.require(len(values) == 1, 'One r_drawviewmodel state required: ' + reply[-200:])
        return values[0] in ('1', 'true')

    original = query()
    io.require(original, 'Normal enabled viewmodel setting required')
    on = rgb(read_window(process))
    io.require(int(on.max()) >= 32, 'Window read lacks a visible image')
    try:
        exchange(send, read, ['r_drawviewmodel 0'])
        io.require(not query(), 'Owned demo refused the viewmodel visibility control')
        read(.25)
        off = rgb(read_window(process))
    finally:
        exchange(send, read, ['r_drawviewmodel 1'])
        io.require(query() == original, 'Owned client did not restore the viewmodel control')
    read(.25)
    restored = rgb(read_window(process))
    return dict(tick=tick, width=WIDTH, height=HEIGHT, viewmodel_control_restored=True,
                measured_in_memory=3, frames_saved=0, **measure(on, off, restored))
